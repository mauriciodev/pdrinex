// Text helpers and errors shared by the RINEX reader and the CRINEX decoder (C++20).
//
// Memory-safety rules (see docs/architecture.md):
//  - Every column access goes through field(), which clips to the line and never throws.
//  - Lines are std::string_view into one owned buffer; nothing outlives the buffer.
//  - No raw char passed to <cctype> (UB for negative values); use the ASCII helpers below.
#pragma once

#include <charconv>
#include <cstddef>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>

namespace pdrinex {

[[nodiscard]] constexpr bool is_space(char c) { return c == ' ' || c == '\t'; }
[[nodiscard]] constexpr bool is_digit(char c) { return c >= '0' && c <= '9'; }

[[nodiscard]] constexpr std::string_view trim(std::string_view s) {
    while (!s.empty() && is_space(s.front())) s.remove_prefix(1);
    while (!s.empty() && is_space(s.back())) s.remove_suffix(1);
    return s;
}

[[nodiscard]] constexpr std::string_view rtrim(std::string_view s) {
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

// Error with a 1-based input line number; the message starts with "line N: ".
class ParseError : public std::runtime_error {
public:
    ParseError(std::size_t line_no, const std::string &what)
        : std::runtime_error("line " + std::to_string(line_no) + ": " + what),
          line_no_(line_no) {}
    [[nodiscard]] std::size_t line_no() const { return line_no_; }

private:
    std::size_t line_no_;
};

// Integer field. Blank -> `blank_value`; anything else must be a whole integer.
[[nodiscard]] inline int to_int(std::string_view s, std::size_t line_no, int blank_value = 0) {
    s = trim(s);
    if (s.empty()) return blank_value;
    int v = 0;
    auto [ptr, ec] = std::from_chars(s.data(), s.data() + s.size(), v);
    if (ec != std::errc{} || ptr != s.data() + s.size())
        throw ParseError(line_no, "bad integer '" + std::string(s) + "'");
    return v;
}

}  // namespace pdrinex
