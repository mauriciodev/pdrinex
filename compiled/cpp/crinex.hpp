// Hatanaka compact RINEX (CRINEX 1.0 and 3.0) decoder (C++20).
#pragma once

#include <string>
#include <string_view>

namespace pdrinex {

// Decode a whole compact RINEX file to RINEX text, like CRX2RNX: lines end in '\n' and have
// trailing blanks removed. Output is identical to pdrinex.hatanaka's pure-Python decoder.
// Throws ParseError (with the input line number) on malformed input.
[[nodiscard]] std::string crinex_decode(std::string_view data);

}  // namespace pdrinex
