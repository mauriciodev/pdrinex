// Hatanaka compact RINEX (CRINEX 1.0 and 3.0) decoder (C++20).
//
// Same rules as the pure-Python reference (src/pdrinex/hatanaka.py), decoded in one pass:
//  - Text lines (epoch lines, LLI/SSI flags) are changes against the previous line: ' ' keeps
//    the old character, '&' blanks it, anything else replaces it. Flags are differenced per
//    satellite against its previous epoch; a satellite absent from the previous epoch starts
//    from blanks. In CRINEX 1.0 a blank observation blanks its flags (also as the base for
//    the next epoch).
//  - Values are integers (thousandths for observations). "n&value" starts an arc of order n;
//    each following value is a difference whose order ramps 1..n. A difference must continue
//    an arc of the same satellite and observation type from the immediately preceding epoch.
//
// Memory safety: column access through field(); differences use unsigned 64-bit arithmetic
// (wraparound is defined and exact, like the reference's int64 sums); fixed buffers are
// bounds-checked before writing.
#include "crinex.hpp"

#include "common.hpp"

#include <algorithm>
#include <array>
#include <cstdint>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace pdrinex {
namespace {

constexpr int kMaxOrder = 9;  // the order is one digit

// Apply a text difference to `text` in place.
void repair(std::string &text, std::string_view diff) {
    if (text.size() < diff.size()) text.resize(diff.size(), ' ');
    for (std::size_t i = 0; i < diff.size(); ++i) {
        if (diff[i] == '&')
            text[i] = ' ';
        else if (diff[i] != ' ')
            text[i] = diff[i];
    }
}

[[nodiscard]] bool parse_i64(std::string_view s, std::int64_t &out) {
    if (s.empty()) return false;
    const char *first = s.data();
    const char *last = s.data() + s.size();
    if (*first == '+') ++first;  // from_chars rejects a leading '+'
    auto [ptr, ec] = std::from_chars(first, last, out);
    return ec == std::errc{} && ptr == last;
}

// Difference decoder for one series (one satellite + observation type, or the clock).
struct Arc {
    int n = -1;        // arc order; -1 = no arc
    int k = 0;         // current difference order (ramps up to n)
    std::int64_t last_epoch = -2;
    std::array<std::uint64_t, kMaxOrder + 1> d{};

    void start(int order, std::int64_t value) {
        n = order;
        k = 0;
        d[0] = static_cast<std::uint64_t>(value);
    }

    // Next value from a difference of order k (ramping) or n (steady).
    [[nodiscard]] std::int64_t next(std::int64_t diff) {
        std::array<std::uint64_t, kMaxOrder + 1> cur{};
        cur[0] = static_cast<std::uint64_t>(diff);
        if (k < n) {
            ++k;
            for (int j = 0; j < k; ++j) cur[j + 1] = cur[j] + d[j];
        } else {
            for (int j = 0; j < k; ++j) cur[j + 1] = cur[j] + d[j + 1];
        }
        d = cur;
        return static_cast<std::int64_t>(d[k]);
    }

    [[nodiscard]] std::int64_t value() const { return static_cast<std::int64_t>(d[k]); }
};

struct SatState {
    std::vector<Arc> arcs;  // one per observation type
    std::string flags;      // LLI/SSI pairs, as decoded for the last epoch
    std::int64_t last_epoch = -2;
};

// Integer with an implied decimal point, exactly; a zero integer part is omitted like
// CRX2RNX's clock output (".000000002000"), right-aligned to `width` (never truncated).
void append_scaled(std::string &out, std::int64_t value, int decimals, std::size_t width) {
    const bool neg = value < 0;
    const std::uint64_t mag = neg ? 0 - static_cast<std::uint64_t>(value)
                                  : static_cast<std::uint64_t>(value);
    std::uint64_t scale = 1;
    for (int i = 0; i < decimals; ++i) scale *= 10;
    const std::uint64_t whole = mag / scale;
    std::string frac = std::to_string(mag % scale);
    std::string text = neg ? "-" : "";
    if (whole) text += std::to_string(whole);
    text += '.';
    text.append(static_cast<std::size_t>(decimals) - frac.size(), '0');
    text += frac;
    if (text.size() < width) out.append(width - text.size(), ' ');
    out += text;
}

// F14.3 of integer thousandths into exactly 14 chars at `dst`.
void write_f14_3(char *dst, std::int64_t value, std::size_t line_no) {
    constexpr std::int64_t kLimit = 10'000'000'000'000;  // 10 integer digits
    if (value >= kLimit || value <= -kLimit)
        throw ParseError(line_no, "observation value too large for F14.3");
    const bool neg = value < 0;
    std::int64_t mag = neg ? -value : value;  // safe: |value| < 1e13
    std::int64_t whole = mag / 1000;
    const std::int64_t frac = mag % 1000;
    dst[13] = static_cast<char>('0' + frac % 10);
    dst[12] = static_cast<char>('0' + frac / 10 % 10);
    dst[11] = static_cast<char>('0' + frac / 100);
    dst[10] = '.';
    int col = 9;
    do {
        dst[col--] = static_cast<char>('0' + whole % 10);
        whole /= 10;
    } while (whole && col >= 0);
    if (neg) {
        if (col < 0) throw ParseError(line_no, "observation value too large for F14.3");
        dst[col--] = '-';
    }
    while (col >= 0) dst[col--] = ' ';
}

// Split a CRINEX satellite line like Python's line.split(" ", nt): the first `nt` fields
// are separated by single spaces; whatever follows the nt-th space is the flag difference.
void split_fields(std::string_view line, std::size_t nt, std::vector<std::string_view> &tokens,
                  std::string_view &flag_diff) {
    tokens.clear();
    flag_diff = {};
    std::size_t pos = 0;
    while (tokens.size() < nt) {
        const std::size_t sp = line.find(' ', pos);
        if (sp == std::string_view::npos) {
            tokens.push_back(line.substr(pos));
            break;
        }
        tokens.push_back(line.substr(pos, sp - pos));
        pos = sp + 1;
        if (tokens.size() == nt) flag_diff = line.substr(pos);
    }
    tokens.resize(nt);  // missing trailing fields are blank
}

class Decoder {
public:
    explicit Decoder(std::string_view data) {
        std::size_t pos = 0;
        while (pos < data.size()) {
            std::size_t nl = data.find('\n', pos);
            if (nl == std::string_view::npos) nl = data.size();
            std::string_view line = data.substr(pos, nl - pos);
            if (!line.empty() && line.back() == '\r') line.remove_suffix(1);
            lines_.push_back(line);
            pos = nl + 1;
        }
        out_.reserve(data.size() * 3 + 1024);
    }

    std::string run() {
        if (lines_.empty() || !field(lines_[0], 60, 20).starts_with("CRINEX VERS"))
            throw ParseError(1, "not a compact RINEX file (no CRINEX VERS / TYPE line)");
        const std::string_view version = trim(field(lines_[0], 0, 3));
        if (version != "1.0" && version != "3.0")
            throw ParseError(1, "unsupported CRINEX version '" + std::string(version) + "'");
        v3_ = version == "3.0";
        header();
        body();
        return std::move(out_);
    }

private:
    std::vector<std::string_view> lines_;
    std::string out_;
    bool v3_ = false;
    std::array<int, 128> types_{};  // system char -> number of obs types; '*' = all (RINEX 2)
    bool have_types_ = false;
    std::unordered_map<std::string, SatState> sats_;
    std::vector<std::string_view> tokens_;
    std::string row_;

    void note_types(std::string_view line, std::size_t line_no) {
        const std::string_view label = field(line, 60, 20);
        if (label.starts_with("# / TYPES OF OBSERV") && !is_blank(field(line, 0, 6))) {
            types_['*'] = to_int(field(line, 0, 6), line_no);
            have_types_ = true;
        } else if (label.starts_with("SYS / # / OBS TYPES") && !is_blank(field(line, 0, 1))) {
            const unsigned char sys = static_cast<unsigned char>(line[0]);
            if (sys < types_.size()) types_[sys] = to_int(field(line, 3, 3), line_no);
            have_types_ = true;
        }
    }

    [[nodiscard]] std::size_t types_for(std::string_view sat, std::size_t line_no) const {
        if (types_['*'] > 0) return static_cast<std::size_t>(types_['*']);
        const char sys = sat.empty() || sat[0] == ' ' ? 'G' : sat[0];
        const unsigned char u = static_cast<unsigned char>(sys);
        if (u < types_.size() && types_[u] > 0) return static_cast<std::size_t>(types_[u]);
        throw ParseError(line_no, std::string("no observation types for system '") + sys + "'");
    }

    void header() {
        for (std::size_t i = 2;; ++i) {
            if (i >= lines_.size()) throw ParseError(i, "missing END OF HEADER");
            const std::string_view line = rtrim(lines_[i]);
            out_ += line;
            out_ += '\n';
            note_types(line, i + 1);
            if (field(line, 60, 20).starts_with("END OF HEADER")) {
                next_ = i + 1;
                break;
            }
        }
        if (!have_types_) throw ParseError(next_, "no observation types in header");
    }

    std::size_t next_ = 0;  // index of the next input line

    void body() {
        const char marker = v3_ ? '>' : '&';
        const std::size_t flag_col = v3_ ? 31 : 28;
        const std::size_t n_col = v3_ ? 32 : 29;
        const std::size_t sat_col = v3_ ? 41 : 32;
        const std::size_t n_in = lines_.size();
        std::string epoch_text;
        Arc clock;
        std::int64_t epoch = -1;  // data epoch counter (events not counted)
        std::size_t &i = next_;

        while (i < n_in) {
            const std::string_view line = lines_[i];
            if (line.starts_with('\x1a')) break;
            if (v3_ && line.starts_with('&')) {  // escape line
                ++i;
                continue;
            }
            const std::size_t epoch_line_no = i + 1;
            if (line.starts_with(marker)) epoch_text.clear();
            repair(epoch_text, line);
            ++i;
            const std::string_view et(epoch_text);
            const std::string_view flag = field(et, flag_col, 1);
            const std::string_view nsat_text = trim(field(et, n_col, 3));
            int nsat_i = 0;
            {
                auto [ptr, ec] = std::from_chars(nsat_text.data(),
                                                 nsat_text.data() + nsat_text.size(), nsat_i);
                if (nsat_text.empty() || ec != std::errc{} ||
                    ptr != nsat_text.data() + nsat_text.size() || nsat_i < 0)
                    throw ParseError(epoch_line_no, "bad epoch line");
            }
            const auto nsat = static_cast<std::size_t>(nsat_i);

            if (flag != "0" && flag != "1") {  // event: echo the special records
                if (v3_) {
                    out_ += rtrim(et);
                } else {
                    out_ += ' ';
                    out_ += rtrim(field(et, 1, std::string_view::npos));
                }
                out_ += '\n';
                for (std::size_t r = 0; r < nsat; ++r) {
                    if (i >= n_in) throw ParseError(i, "truncated event record");
                    const std::string_view rec = rtrim(lines_[i]);
                    note_types(rec, i + 1);
                    out_ += rec;
                    out_ += '\n';
                    ++i;
                }
                epoch_text.clear();
                continue;
            }

            if (et.size() < sat_col + 3 * nsat)
                throw ParseError(epoch_line_no, "satellite list shorter than satellite count");
            if (i >= n_in) throw ParseError(i, "missing clock line");
            const std::string_view clock_tok = trim(lines_[i]);
            bool have_clock = false;
            std::int64_t clock_value = 0;
            if (!clock_tok.empty()) {
                clock_value = feed_clock(clock, clock_tok, i + 1);
                have_clock = true;
            } else {
                clock.n = -1;
            }
            ++i;

            write_epoch(et, nsat, sat_col, have_clock, clock_value);
            if (i + nsat > n_in) throw ParseError(n_in, "truncated epoch");
            ++epoch;
            for (std::size_t s = 0; s < nsat; ++s) {
                const std::string_view sat = field(et, sat_col + 3 * s, 3);
                satellite(sat, lines_[i], i + 1, epoch);
                ++i;
            }
        }
    }

    std::int64_t feed_clock(Arc &clock, std::string_view tok, std::size_t line_no) {
        std::int64_t v = 0;
        if (tok.size() > 1 && tok[1] == '&') {
            if (!is_digit(tok[0]) || !parse_i64(tok.substr(2), v))
                throw ParseError(line_no, "bad clock value '" + std::string(tok) + "'");
            clock.start(tok[0] - '0', v);
            return clock.value();
        }
        if (!parse_i64(tok, v))
            throw ParseError(line_no, "bad clock value '" + std::string(tok) + "'");
        if (clock.n < 0)
            throw ParseError(line_no, "clock difference without arc initialization");
        return clock.next(v);
    }

    void write_epoch(std::string_view et, std::size_t nsat, std::size_t sat_col,
                     bool have_clock, std::int64_t clock_value) {
        row_.clear();
        if (v3_) {
            row_ += field(et, 0, 35);
            if (row_.size() < 41) row_.append(41 - row_.size(), ' ');
            if (have_clock) append_scaled(row_, clock_value, 12, 15);
            out_ += rtrim(row_);
            out_ += '\n';
            return;
        }
        row_ += ' ';
        row_ += field(et, 1, 31);
        row_ += field(et, sat_col, 3 * std::min<std::size_t>(nsat, 12));
        if (have_clock) {
            if (row_.size() < 68) row_.append(68 - row_.size(), ' ');
            append_scaled(row_, clock_value, 9, 12);
        }
        out_ += rtrim(row_);
        out_ += '\n';
        for (std::size_t k = 12; k < nsat; k += 12) {
            row_.assign(32, ' ');
            row_ += field(et, sat_col + 3 * k, 3 * std::min<std::size_t>(nsat - k, 12));
            out_ += rtrim(row_);
            out_ += '\n';
        }
    }

    void satellite(std::string_view sat, std::string_view line, std::size_t line_no,
                   std::int64_t epoch) {
        const std::size_t nt = types_for(sat, line_no);
        SatState &st = sats_[std::string(sat)];
        if (st.arcs.size() < nt) st.arcs.resize(nt);
        std::string_view flag_diff;
        split_fields(line, nt, tokens_, flag_diff);

        // Flags: base is this satellite's flags from the previous epoch, else blanks.
        if (st.last_epoch != epoch - 1) st.flags.clear();
        if (st.flags.size() < 2 * nt) st.flags.resize(2 * nt, ' ');
        repair(st.flags, flag_diff);
        st.last_epoch = epoch;

        // One row: v3 "SAT" + 16 columns per type; v1 16 columns per type, 5 per line.
        row_.assign((v3_ ? 3 : 0) + 16 * nt, ' ');
        char *fields = row_.data() + (v3_ ? 3 : 0);
        if (v3_) row_.replace(0, 3, sat.substr(0, 3));
        for (std::size_t j = 0; j < nt; ++j) {
            const std::string_view tok = tokens_[j];
            Arc &arc = st.arcs[j];
            char *f = fields + 16 * j;
            if (tok.empty()) {
                if (!v3_) {  // blank observation -> blank flags, also for the next epoch
                    st.flags[2 * j] = ' ';
                    st.flags[2 * j + 1] = ' ';
                }
            } else {
                std::int64_t v = 0;
                if (tok.size() > 1 && tok[1] == '&') {
                    if (!is_digit(tok[0]) || !parse_i64(tok.substr(2), v))
                        throw ParseError(line_no, "bad value '" + std::string(tok) + "'");
                    arc.start(tok[0] - '0', v);
                    v = arc.value();
                } else {
                    if (!parse_i64(tok, v))
                        throw ParseError(line_no, "bad value '" + std::string(tok) + "'");
                    if (arc.n < 0 || arc.last_epoch != epoch - 1)
                        throw ParseError(line_no, "difference without arc initialization");
                    v = arc.next(v);
                }
                arc.last_epoch = epoch;
                write_f14_3(f, v, line_no);
            }
            f[14] = st.flags[2 * j];
            f[15] = st.flags[2 * j + 1];
        }

        if (v3_) {
            out_ += rtrim(row_);
            out_ += '\n';
            return;
        }
        const std::string_view row(row_);
        for (std::size_t start = 0; start < row.size(); start += 80) {
            out_ += rtrim(row.substr(start, 80));
            out_ += '\n';
        }
    }
};

}  // namespace

std::string crinex_decode(std::string_view data) { return Decoder(data).run(); }

}  // namespace pdrinex
