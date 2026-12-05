# RINEX / SP3 format notes

Parsing details that are easy to get wrong.

## Observation files

- **RINEX 3.0x / 4.0x:** epoch lines start with `>`. Each satellite line is `SNN` followed by
  16-character fields: `F14.3` value, LLI digit, SSI digit. Observation types per system come from
  `SYS / # / OBS TYPES` header records, which continue on following lines.
- **RINEX 2.x:** the satellite list is in the epoch header (continuation lines after 12
  satellites). Observation lines carry no satellite ID and wrap at 80 columns (5 observations per
  line), in the order of the epoch's satellite list.
- Epoch flags > 1 introduce header records or events, not observations.

## Navigation files

- Values are 19-character `D19.12` fields; replace `D`/`d` with `E` before parsing.
- Record length differs by system (GLONASS/SBAS records are shorter than GPS/Galileo/BeiDou).
- RINEX 4 NAV adds `> EPH / STO / EOP / ION` record headers.

## SP3

- Header ends at the first `*` epoch line. `P` lines hold position in km and clock in µs.

## General

- Handle CRLF line endings and lines whose trailing spaces were trimmed (shorter than 80 columns).
- Compressed inputs (`.gz`, `.Z`) are a later step; keep the reader input-agnostic so
  decompression can be added in front of it. Hatanaka `.crx` / `.YYd` are decoded by
  `pdrinex.hatanaka` (see `architecture.md`).
- CRINEX output matches CRX2RNX exactly, including its quirks: in the epoch line, the receiver
  clock offset is written without a leading zero (`.000000002000`).
