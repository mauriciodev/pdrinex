#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <fstream>
#include <sstream>
#include <regex>
#include <string>
#include <vector>
#include <map>
#include <cctype>

namespace py = pybind11;

/* ----------------------------------------------------
 *  Basic Data Types
 - *----------------------------------------------------*/
struct Observation {
    std::string sat;
    std::vector<double> values;
};

struct Epoch {
    std::string time;
    int numSats{};
    std::vector<std::string> sats;           // for RINEX 2.x
    std::vector<Observation> observations;
};

struct NavRecord {
    std::string sat;
    std::vector<std::vector<double>> lines;  // 8–10 lines of 4 floats each
};

/* ----------------------------------------------------
 *  HEADER PARSING
 - *----------------------------------------------------*/
bool parse_header(std::ifstream &in,
                  std::map<std::string, std::string> &header,
                  int &rinex_version,
                  std::string &file_type)
{
    std::string line;

    while (std::getline(in, line)) {
        if (line.find("END OF HEADER") != std::string::npos)
            return true;

        if (line.size() >= 60) {
            std::string label = line.substr(60);

            if (label.find("RINEX VERSION / TYPE") != std::string::npos) {
                std::string v = line.substr(0, 9);
                rinex_version = std::stoi(v);
                header["version"] = v;

                // File type (O, N, ...) at col 21
                file_type = std::string(1, line[20]);
                header["type"] = file_type;
            }
        }
    }
    return false;
}

/* ====================================================
 *  RINEX OBS PARSING
 = *=====================================================*/

/* -----------------------------------------
 *  RINEX 3.x epoch
 - *-----------------------------------------*/
Epoch parse_epoch_rnx3(const std::string &line) {
    Epoch e;
    std::regex epochRegex(
        R"(^>\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+([\d\.]+)\s+\d+\s+(\d+))"
    );

    std::smatch m;
    if (std::regex_search(line, m, epochRegex)) {
        std::ostringstream t;
        t << m[1] << "-" << m[2] << "-" << m[3] << " "
          << m[4] << ":" << m[5] << ":" << m[6];
        e.time = t.str();
        e.numSats = std::stoi(m[7]);
    }
    return e;
}

/* -----------------------------------------
 *  RINEX 2.x epoch (multi-line satellite list)
 - *-----------------------------------------*/
Epoch parse_epoch_rnx2(const std::string &line,
                       std::ifstream &in)
{
    Epoch e;

    if (line.size() < 32)
        return e;

    int year   = std::stoi(line.substr(0, 3));
    int month  = std::stoi(line.substr(3, 3));
    int day    = std::stoi(line.substr(6, 3));
    int hour   = std::stoi(line.substr(9, 3));
    int minute = std::stoi(line.substr(12, 3));
    double sec = std::stod(line.substr(15, 11));

    int fullYear = (year < 80 ? 2000 + year : 1900 + year);

    std::ostringstream t;
    t << fullYear << "-" << month << "-" << day
    << " " << hour << ":" << minute << ":" << sec;
    e.time = t.str();

    e.numSats = std::stoi(line.substr(29, 3));

    // --- Parse initial satellite list ---
    std::string sats_block = line.substr(32);

    // Extract 3-char satellite blocks
    for (size_t i = 0; i + 2 < sats_block.size(); i += 3) {
        std::string sat = sats_block.substr(i, 3);
        if (std::isalnum(sat[0]))
            e.sats.push_back(sat);
    }

    // --- Continuation lines ---
    while ((int)e.sats.size() < e.numSats) {
        std::string cont;
        if (!std::getline(in, cont))
            break;
        for (size_t i = 0; i + 2 < cont.size(); i += 3) {
            std::string sat = cont.substr(i, 3);
            if (std::isalnum(sat[0]))
                e.sats.push_back(sat);
            if ((int)e.sats.size() == e.numSats)
                break;
        }
    }
    return e;
}

/* -----------------------------------------
 *  OBS line parser
 - *-----------------------------------------*/
Observation parse_obs(const std::string &line, const std::string &sat) {
    Observation o;
    o.sat = sat;

    for (size_t i = 3; i < line.size(); i += 16) {
        try {
            o.values.push_back(std::stod(line.substr(i, 14)));
        } catch (...) {
            o.values.push_back(0.0);
        }
    }
    return o;
}

/* ====================================================
 *  RINEX NAV PARSING
 = *=====================================================*/

/*
 *  Each NAV record:
 *  RINEX 2: 8 lines of 4 values each
 *  RINEX 3: 8–10 lines of 4 values each
 */
std::vector<double> parse_nav_line(const std::string &line) {
    std::vector<double> out;

    // fields: columns 4–22, 23–41, 42–60, 61–79
    const int positions[4][2] = {
        { 4, 19 }, {23, 38}, {42, 57}, {61, 76}
    };

    for (int i = 0; i < 4; i++) {
        int start = positions[i][0];
        int end   = positions[i][1];
        if (end <= (int)line.size()) {
            try {
                out.push_back(std::stod(line.substr(start, end - start + 1)));
            } catch (...) {
                out.push_back(0.0);
            }
        }
    }
    return out;
}

NavRecord parse_nav_record(const std::string &firstLine,
                           int numLines,
                           std::ifstream &in)
{
    NavRecord rec;

    // Satellite ID 1–3
    rec.sat = firstLine.substr(0, 3);

    rec.lines.push_back(parse_nav_line(firstLine));

    for (int i = 1; i < numLines; i++) {
        std::string l;
        if (!std::getline(in, l))
            break;
        rec.lines.push_back(parse_nav_line(l));
    }
    return rec;
}

/* ====================================================
 *  MAIN LOADER: OBS or NAV
 = *=====================================================*/

py::dict read_rinex(const std::string &path) {
    std::ifstream in(path);
    if (!in)
        throw std::runtime_error("Cannot open file");

    std::map<std::string, std::string> header;
    int rinex_version = 0;
    std::string file_type;

    if (!parse_header(in, header, rinex_version, file_type))
        throw std::runtime_error("Invalid RINEX header");

    bool is_obs = (file_type == "O");
    bool is_nav = (file_type == "N" || file_type == "G" || file_type == "L" ||
    file_type == "E" || file_type == "J" || file_type == "C");

    if (!is_obs && !is_nav)
        throw std::runtime_error("Unsupported RINEX type");

    /* ------------------------------------------------
     *      OBSERVATION FILE
     *   ------------------------------------------------*/
    if (is_obs) {
        bool r3 = rinex_version >= 3;
        std::vector<py::dict> epochs;

        Epoch curr;
        bool active = false;
        std::string line;

        while (std::getline(in, line)) {
            // RINEX 3 epoch
            if (r3 && line.size() > 0 && line[0] == '>') {
                if (active) {
                    py::dict e;
                    e["time"] = curr.time;
                    e["num_sats"] = curr.numSats;

                    std::vector<py::dict> obsList;
                    for (auto &o : curr.observations) {
                        py::dict d;
                        d["sat"] = o.sat;
                        d["values"] = o.values;
                        obsList.push_back(d);
                    }
                    e["observations"] = obsList;
                    epochs.push_back(e);
                }

                curr = parse_epoch_rnx3(line);
                curr.observations.clear();
                active = true;
                continue;
            }

            // RINEX 2 epoch
            if (!r3 && std::isdigit(line[0])) {
                if (active) {
                    py::dict e;
                    e["time"] = curr.time;
                    e["num_sats"] = curr.numSats;

                    std::vector<py::dict> obsList;
                    for (auto &o : curr.observations) {
                        py::dict d;
                        d["sat"] = o.sat;
                        d["values"] = o.values;
                        obsList.push_back(d);
                    }
                    e["observations"] = obsList;
                    epochs.push_back(e);
                }

                curr = parse_epoch_rnx2(line, in);
                curr.observations.clear();
                active = true;
                continue;
            }

            // RINEX 3 sat obs
            if (r3 && active && line.size() >= 3 &&
                std::isalpha(line[0]) && std::isdigit(line[1]))
            {
                curr.observations.push_back(parse_obs(line, line.substr(0,3)));
            }

            // RINEX 2 sat obs (in same order as epic sats)
            if (!r3 && active) {
                for (auto &s : curr.sats) {
                    if (line.size() >= 3 && line.substr(0,3) == s) {
                        curr.observations.push_back(parse_obs(line, s));
                    }
                }
            }
        }

        // final epoch
        if (active) {
            py::dict e;
            e["time"] = curr.time;
            e["num_sats"] = curr.numSats;
            std::vector<py::dict> obsList;
            for (auto &o : curr.observations) {
                py::dict d;
                d["sat"] = o.sat;
                d["values"] = o.values;
                obsList.push_back(d);
            }
            e["observations"] = obsList;
            epochs.push_back(e);
        }

        py::dict out;
        out["type"] = "obs";
        out["header"] = header;
        out["epochs"] = epochs;
        return out;
    }

    /* ------------------------------------------------
     *      NAVIGATION FILE
     *   ------------------------------------------------*/
    if (is_nav) {
        std::vector<py::dict> nav;

        int nav_lines = (rinex_version >= 3 ? 8 : 8);

        std::string line;
        while (std::getline(in, line)) {
            if (line.size() < 3)
                continue;

            if (!std::isalnum(line[0])) continue;

            NavRecord rec = parse_nav_record(line, nav_lines, in);

            py::dict d;
            d["sat"] = rec.sat;
            d["lines"] = rec.lines;

            nav.push_back(d);
        }

        py::dict out;
        out["type"] = "nav";
        out["header"] = header;
        out["records"] = nav;
        return out;
    }

    throw std::runtime_error("Unhandled RINEX type");
}

/* ----------------------------------------------------
 *  Python Module
 - *----------------------------------------------------*/
PYBIND11_MODULE(rinex_reader, m) {
    m.doc() = "RINEX 2/3 OBS + NAV reader (C++/pybind11)";
    m.def("read_rinex", &read_rinex, "Read a RINEX OBS/NAV file");
}
