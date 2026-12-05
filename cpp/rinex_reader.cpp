// RINEX 2/3 OBS and NAV reader (C++20, pybind11).
//
// Memory-safety rules for this file:
//  - Every column access goes through field(), which clips to the line and never throws.
//  - Lines are std::string_view into one owned buffer; nothing outlives the buffer.
//  - No raw char passed to <cctype> (UB for negative values); use the ASCII helpers below.
//  - Numbers are parsed from bounded views; blank fields become NaN, malformed ones throw
//    with the line number.
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <charconv>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <limits>
#include <map>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace py = pybind11;

namespace {

constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();

/* ---------------------------------------------------------------- text helpers */

[[nodiscard]] constexpr bool is_space(char c) { return c == ' ' || c == '\t'; }
[[nodiscard]] constexpr bool is_digit(char c) { return c >= '0' && c <= '9'; }

[[nodiscard]] constexpr std::string_view trim(std::string_view s) {
    while (!s.empty() && is_space(s.front())) s.remove_prefix(1);
    while (!s.empty() && is_space(s.back())) s.remove_suffix(1);
    return s;
}

// Columns [start, start+width) of a line, clipped to the line: never throws, never reads
// past the end. Short lines (trimmed trailing spaces) just give shorter or empty fields.
[[nodiscard]] constexpr std::string_view field(std::string_view line, std::size_t start,
                                               std::size_t width) {
    if (start >= line.size()) return {};
    return line.substr(start, width);
}

[[nodiscard]] constexpr bool is_blank(std::string_view s) { return trim(s).empty(); }

class ParseError : public std::runtime_error {
public:
    ParseError(std::size_t line_no, const std::string &what)
        : std::runtime_error("line " + std::to_string(line_no) + ": " + what) {}
};

// Integer field. Blank -> `blank_value`; anything else must be a whole integer.
[[nodiscard]] int to_int(std::string_view s, std::size_t line_no, int blank_value = 0) {
    s = trim(s);
    if (s.empty()) return blank_value;
    int v = 0;
    auto [ptr, ec] = std::from_chars(s.data(), s.data() + s.size(), v);
    if (ec != std::errc{} || ptr != s.data() + s.size())
        throw ParseError(line_no, "bad integer '" + std::string(s) + "'");
    return v;
}

// Floating field, accepting Fortran 'D' exponents. Blank -> NaN.
[[nodiscard]] double to_double(std::string_view s, std::size_t line_no) {
    s = trim(s);
    if (s.empty()) return kNaN;
    // Bounded local copy: lets us rewrite D->E and gives a NUL-terminated string for the
    // strtod fallback. RINEX numeric fields are at most 19 chars.
    char buf[40];
    if (s.size() >= sizeof(buf)) throw ParseError(line_no, "numeric field too long");
    std::size_t n = 0;
    for (char c : s) buf[n++] = (c == 'D' || c == 'd') ? 'E' : c;
    buf[n] = '\0';
    // RINEX writes '.5' and '-.5'; both parsers below accept that.
    double v = 0.0;
#if defined(__cpp_lib_to_chars) && __cpp_lib_to_chars >= 201611L && !defined(__APPLE__)
    const char *first = buf;
    if (*first == '+') ++first;  // from_chars rejects a leading '+'
    auto [ptr, ec] = std::from_chars(first, buf + n, v);
    if (ec != std::errc{} || ptr != buf + n)
        throw ParseError(line_no, "bad number '" + std::string(s) + "'");
#else
    char *end = nullptr;
    v = std::strtod(buf, &end);
    if (end != buf + n) throw ParseError(line_no, "bad number '" + std::string(s) + "'");
#endif
    return v;
}

/* ---------------------------------------------------------------- line reader */

// Owns the whole file and hands out lines as views (CR stripped).
class LineReader {
public:
    explicit LineReader(std::string data) : data_(std::move(data)) {}

    [[nodiscard]] std::optional<std::string_view> next() {
        if (pos_ >= data_.size()) return std::nullopt;
        std::string_view rest(data_);
        rest.remove_prefix(pos_);
        std::size_t nl = rest.find('\n');
        std::string_view line = rest.substr(0, nl);
        pos_ += (nl == std::string_view::npos) ? rest.size() : nl + 1;
        if (!line.empty() && line.back() == '\r') line.remove_suffix(1);
        ++line_no_;
        return line;
    }

    // Next line, or an empty line past EOF (truncated files then fail field checks, not UB).
    [[nodiscard]] std::string_view next_or_empty() { return next().value_or(std::string_view{}); }

    [[nodiscard]] std::size_t line_no() const { return line_no_; }

private:
    std::string data_;
    std::size_t pos_ = 0;
    std::size_t line_no_ = 0;
};

[[nodiscard]] std::string read_file(const std::string &path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) throw std::runtime_error("cannot open file: " + path);
    std::ostringstream ss;
    ss << in.rdbuf();
    return std::move(ss).str();
}

/* ---------------------------------------------------------------- header */

struct Header {
    std::string version;  // as written, e.g. "3.04"
    double version_num = 0.0;
    char file_type = ' ';  // 'O', 'N', 'G', 'E', ...
    char system = ' ';     // satellite system column (obs: 'M', 'G', ...; nav v3: 'G', 'M', ...)
    // Observation types per system. RINEX 2 has one list for all systems, stored under "*".
    std::map<std::string, std::vector<std::string>> obs_types;
};

[[nodiscard]] Header parse_header(LineReader &r) {
    Header h;
    bool seen_version = false;
    std::string current_sys;  // RINEX 3 OBS TYPES continuation lines
    int rnx2_ntypes = 0;

    while (auto opt = r.next()) {
        std::string_view line = *opt;
        std::string_view label = field(line, 60, 20);
        if (label.starts_with("END OF HEADER")) {
            if (!seen_version) throw ParseError(r.line_no(), "missing RINEX VERSION / TYPE");
            if (rnx2_ntypes != 0 && h.obs_types["*"].size() != static_cast<std::size_t>(rnx2_ntypes))
                throw ParseError(r.line_no(), "# / TYPES OF OBSERV count does not match list");
            return h;
        }
        if (label.starts_with("CRINEX VERS")) {
            throw ParseError(r.line_no(),
                             "Hatanaka-compressed (CRINEX) files are not supported yet");
        }
        if (label.starts_with("RINEX VERSION / TYPE")) {
            h.version = std::string(trim(field(line, 0, 9)));
            h.version_num = to_double(field(line, 0, 9), r.line_no());
            h.file_type = field(line, 20, 1).empty() ? ' ' : line[20];
            h.system = field(line, 40, 1).empty() ? ' ' : line[40];
            seen_version = true;
        } else if (label.starts_with("SYS / # / OBS TYPES")) {  // RINEX 3/4
            if (!is_blank(field(line, 0, 1))) {
                current_sys = std::string(1, line[0]);
                h.obs_types[current_sys].clear();
            }
            if (current_sys.empty()) throw ParseError(r.line_no(), "OBS TYPES without system");
            for (std::size_t k = 0; k < 13; ++k) {
                std::string_view t = trim(field(line, 7 + 4 * k, 3));
                if (!t.empty()) h.obs_types[current_sys].emplace_back(t);
            }
        } else if (label.starts_with("# / TYPES OF OBSERV")) {  // RINEX 2
            if (!is_blank(field(line, 0, 6))) rnx2_ntypes = to_int(field(line, 0, 6), r.line_no());
            for (std::size_t k = 0; k < 9; ++k) {
                std::string_view t = trim(field(line, 10 + 6 * k, 2));
                if (!t.empty()) h.obs_types["*"].emplace_back(t);
            }
        }
    }
    throw ParseError(r.line_no(), "missing END OF HEADER");
}

/* ---------------------------------------------------------------- time */

// "YYYY-MM-DD HH:MM:SS.fffffff" from fields; seconds keep 7 decimals (RINEX OBS precision).
[[nodiscard]] std::string format_time(int year, int month, int day, int hour, int minute,
                                      double sec) {
    char buf[48];
    std::snprintf(buf, sizeof(buf), "%04d-%02d-%02d %02d:%02d:%010.7f", year, month, day, hour,
                  minute, sec);
    return buf;
}

[[nodiscard]] int full_year(int yy) { return yy < 80 ? 2000 + yy : 1900 + yy; }

/* ---------------------------------------------------------------- OBS */

struct SatObs {
    std::string sat;
    std::vector<double> values;  // one per obs type of the system; NaN when blank
};

struct Epoch {
    std::string time;
    int flag = 0;
    int num_sats = 0;
    std::vector<SatObs> observations;
};

// RINEX 2 satellite IDs: blank system means GPS, blank tens digit means zero ("G 1" -> "G01").
[[nodiscard]] std::string normalize_sat(std::string_view s) {
    std::string out(3, '0');
    out[0] = (s.empty() || s[0] == ' ') ? 'G' : s[0];
    if (s.size() > 1 && s[1] != ' ') out[1] = s[1];
    if (s.size() > 2 && s[2] != ' ') out[2] = s[2];
    return out;
}

[[nodiscard]] const std::vector<std::string> &types_for(const Header &h, char sys,
                                                        std::size_t line_no) {
    if (auto it = h.obs_types.find("*"); it != h.obs_types.end()) return it->second;
    if (auto it = h.obs_types.find(std::string(1, sys)); it != h.obs_types.end())
        return it->second;
    throw ParseError(line_no, std::string("no observation types for system '") + sys + "'");
}

// Skip `n` lines (event records after epoch flags 2-6).
void skip_lines(LineReader &r, int n) {
    for (int i = 0; i < n; ++i) (void)r.next_or_empty();
}

[[nodiscard]] std::vector<Epoch> read_obs_rnx3(LineReader &r, const Header &h) {
    std::vector<Epoch> epochs;
    while (auto opt = r.next()) {
        std::string_view line = *opt;
        if (is_blank(line)) continue;
        if (!line.starts_with(">"))
            throw ParseError(r.line_no(), "expected epoch line starting with '>'");
        const std::size_t ln = r.line_no();
        Epoch e;
        e.flag = to_int(field(line, 31, 1), ln);
        e.num_sats = to_int(field(line, 32, 3), ln);
        if (e.flag > 1) {  // event: num_sats counts special records, not satellites
            skip_lines(r, e.num_sats);
            continue;
        }
        e.time = format_time(to_int(field(line, 2, 4), ln), to_int(field(line, 7, 2), ln),
                             to_int(field(line, 10, 2), ln), to_int(field(line, 13, 2), ln),
                             to_int(field(line, 16, 2), ln), to_double(field(line, 18, 11), ln));
        e.observations.reserve(static_cast<std::size_t>(e.num_sats));
        for (int s = 0; s < e.num_sats; ++s) {
            std::string_view sl = r.next_or_empty();
            const std::size_t sln = r.line_no();
            std::string_view sat = field(sl, 0, 3);
            if (sat.size() < 3 || is_space(sat[0]))
                throw ParseError(sln, "expected satellite observation line");
            const auto &types = types_for(h, sat[0], sln);
            SatObs o{normalize_sat(sat), std::vector<double>(types.size(), kNaN)};
            for (std::size_t i = 0; i < types.size(); ++i)
                o.values[i] = to_double(field(sl, 3 + 16 * i, 14), sln);
            e.observations.push_back(std::move(o));
        }
        epochs.push_back(std::move(e));
    }
    return epochs;
}

[[nodiscard]] std::vector<Epoch> read_obs_rnx2(LineReader &r, const Header &h) {
    const auto &types = types_for(h, 'G', r.line_no());
    const std::size_t lines_per_sat = (types.size() + 4) / 5;  // 5 obs per 80-col line
    std::vector<Epoch> epochs;
    while (auto opt = r.next()) {
        std::string_view line = *opt;
        if (is_blank(line)) continue;
        const std::size_t ln = r.line_no();
        Epoch e;
        e.flag = to_int(field(line, 28, 1), ln);
        e.num_sats = to_int(field(line, 29, 3), ln);
        if (e.flag > 1) {
            skip_lines(r, e.num_sats);
            continue;
        }
        e.time = format_time(full_year(to_int(field(line, 0, 3), ln)),
                             to_int(field(line, 3, 3), ln), to_int(field(line, 6, 3), ln),
                             to_int(field(line, 9, 3), ln), to_int(field(line, 12, 3), ln),
                             to_double(field(line, 15, 11), ln));
        // Satellite list: 12 per line at col 32, continuation lines indented to col 32.
        std::vector<std::string> sats;
        sats.reserve(static_cast<std::size_t>(e.num_sats));
        std::string_view sat_line = line;
        for (int s = 0; s < e.num_sats; ++s) {
            if (s > 0 && s % 12 == 0) sat_line = r.next_or_empty();
            std::string_view id = field(sat_line, 32 + 3 * static_cast<std::size_t>(s % 12), 3);
            if (is_blank(id)) throw ParseError(r.line_no(), "missing satellite in epoch list");
            sats.push_back(normalize_sat(id));
        }
        e.observations.reserve(sats.size());
        for (auto &sat : sats) {
            SatObs o{std::move(sat), std::vector<double>(types.size(), kNaN)};
            for (std::size_t l = 0; l < lines_per_sat; ++l) {
                std::string_view ol = r.next_or_empty();
                for (std::size_t k = 0; k < 5 && l * 5 + k < types.size(); ++k)
                    o.values[l * 5 + k] = to_double(field(ol, 16 * k, 14), r.line_no());
            }
            e.observations.push_back(std::move(o));
        }
        epochs.push_back(std::move(e));
    }
    return epochs;
}

/* ---------------------------------------------------------------- NAV */

struct NavRecord {
    std::string sat;
    std::string time;
    std::vector<double> values;  // all broadcast values in record order; NaN when blank
};

// Reads `count` 19-char values starting at column `start`; stops at the end of the line so
// trailing blank fields are not appended.
void read_nav_values(std::string_view line, std::size_t start, std::size_t count,
                     std::size_t line_no, std::vector<double> &out) {
    for (std::size_t k = 0; k < count; ++k) {
        std::size_t col = start + 19 * k;
        if (col >= line.size() || is_blank(line.substr(col))) break;
        out.push_back(to_double(field(line, col, 19), line_no));
    }
}

// RINEX 2 nav files carry one system, given by the file type.
[[nodiscard]] char rnx2_nav_system(char file_type) {
    switch (file_type) {
        case 'N': return 'G';
        case 'G': return 'R';
        case 'H': return 'S';
        case 'E': return 'E';
        case 'J': return 'J';
        case 'C': return 'C';
        default: return 'G';
    }
}

[[nodiscard]] std::vector<NavRecord> read_nav(LineReader &r, const Header &h) {
    const bool v3 = h.version_num >= 3.0;
    const char sys2 = rnx2_nav_system(h.file_type);
    std::vector<NavRecord> records;
    while (auto opt = r.next()) {
        std::string_view line = *opt;
        const std::size_t ln = r.line_no();
        if (is_blank(line)) continue;
        if (v3) {
            if (line.starts_with(">")) continue;  // RINEX 4 record header: next line is the record
            if (!is_space(line[0])) {             // new record: sat ID in col 0
                NavRecord rec;
                rec.sat = normalize_sat(field(line, 0, 3));
                rec.time = format_time(to_int(field(line, 4, 4), ln), to_int(field(line, 9, 2), ln),
                                       to_int(field(line, 12, 2), ln), to_int(field(line, 15, 2), ln),
                                       to_int(field(line, 18, 2), ln),
                                       to_double(field(line, 21, 2), ln));
                read_nav_values(line, 23, 3, ln, rec.values);
                records.push_back(std::move(rec));
                continue;
            }
            if (records.empty()) throw ParseError(ln, "continuation line before first record");
            read_nav_values(line, 4, 4, ln, records.back().values);
        } else {
            if (!is_blank(field(line, 0, 2))) {  // new record: PRN (I2) in cols 0-1
                NavRecord rec;
                int prn = to_int(field(line, 0, 2), ln);
                char buf[8];
                std::snprintf(buf, sizeof(buf), "%c%02d", sys2, prn);
                rec.sat = buf;
                rec.time = format_time(full_year(to_int(field(line, 2, 3), ln)),
                                       to_int(field(line, 5, 3), ln), to_int(field(line, 8, 3), ln),
                                       to_int(field(line, 11, 3), ln),
                                       to_int(field(line, 14, 3), ln),
                                       to_double(field(line, 17, 5), ln));
                read_nav_values(line, 22, 3, ln, rec.values);
                records.push_back(std::move(rec));
                continue;
            }
            if (records.empty()) throw ParseError(ln, "continuation line before first record");
            read_nav_values(line, 3, 4, ln, records.back().values);
        }
    }
    return records;
}

/* ---------------------------------------------------------------- Python binding */

[[nodiscard]] bool is_nav_type(char t) {
    return t == 'N' || t == 'G' || t == 'H' || t == 'E' || t == 'J' || t == 'C' || t == 'L';
}

py::dict header_to_py(const Header &h) {
    py::dict d;
    d["version"] = h.version;
    d["type"] = std::string(1, h.file_type);
    d["system"] = std::string(1, h.system);
    d["obs_types"] = h.obs_types;
    return d;
}

py::dict read_rinex(const std::string &path) {
    Header h;
    std::vector<Epoch> epochs;
    std::vector<NavRecord> nav;
    bool is_obs = false;
    {
        py::gil_scoped_release release;  // parsing touches no Python objects
        LineReader r(read_file(path));
        h = parse_header(r);
        if (h.file_type == 'O') {
            is_obs = true;
            epochs = h.version_num >= 3.0 ? read_obs_rnx3(r, h) : read_obs_rnx2(r, h);
        } else if (is_nav_type(h.file_type)) {
            nav = read_nav(r, h);
        } else {
            throw std::runtime_error(std::string("unsupported RINEX file type '") + h.file_type +
                                     "'");
        }
    }

    py::dict out;
    out["header"] = header_to_py(h);
    if (is_obs) {
        py::list eps;
        for (const auto &e : epochs) {
            py::dict ed;
            ed["time"] = e.time;
            ed["flag"] = e.flag;
            ed["num_sats"] = e.num_sats;
            py::list obs;
            for (const auto &o : e.observations) {
                py::dict od;
                od["sat"] = o.sat;
                od["values"] = o.values;
                obs.append(od);
            }
            ed["observations"] = obs;
            eps.append(ed);
        }
        out["type"] = "obs";
        out["epochs"] = eps;
    } else {
        py::list recs;
        for (const auto &n : nav) {
            py::dict rd;
            rd["sat"] = n.sat;
            rd["time"] = n.time;
            rd["values"] = n.values;
            recs.append(rd);
        }
        out["type"] = "nav";
        out["records"] = recs;
    }
    return out;
}

}  // namespace

PYBIND11_MODULE(_core, m) {
    m.doc() = "RINEX 2/3 OBS + NAV reader (C++20/pybind11)";
    m.def("read_rinex", &read_rinex, py::arg("path"),
          "Read a RINEX OBS or NAV file into nested dicts (experimental).");
}
