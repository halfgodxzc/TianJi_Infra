# Changelog

All notable changes to **TianJi_Infra** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.3] - 2026-12-29

### Fixed
- **Hot-Cannon Settlement & Non-Jiao Kong Penalty (`热炮分有叫/没叫结算 + 没叫包杠只赔有叫`)**:
  - **Hot-cannon discarder with jiao (`有叫点热炮`)**: burns all of their own chickens (including responsibility chicken gains) and kongs (`AnKan` / `Kakan` / `Daiminkan`), and **cannot receive** reversed chickens, reversed responsibility chickens, or reversed kongs from non-jiao opponents.
  - **Hot-cannon discarder without jiao (`没叫点热炮`)**: is NOT exempt from penalties — still pays their exposed/discarded chickens and their kongs (`AnKan` / `Kakan` / `Daiminkan`) to ready (and unburned) opponents.
  - **Non-jiao kong penalty (`没叫包杠`)**: reversed kong bean payments now go **only to ready (and unburned) recipients**, consistent with reversed chickens and exhaustive-draw settlement.
  - Updated C++ engine (`chicken.cpp`, `bean_scoring.cpp`, `round_settlement.cpp`, `chicken_attribution.cpp`), unit tests, bilingual rulebooks, and headless LLM rules prompt.

## [0.2.2] - 2026-12-29

### Fixed
- **Hot-Cannon Kong Bean Burn (`热炮烧鸡烧杠`)**: When a player deals into a hot cannon (first discard after a completed kong), all of that player's kong bean payments (`AnKan` / `Kakan` / `Daiminkan`) for the round are now burned (zeroed out, neither collected nor reverse-paid) alongside their chickens. Added `BeanItem.is_burned` in C++ & Python bindings, unit tests (`bean_scoring_test`, `arena_test`), and updated bilingual rules & headless LLM prompt docs.

## [0.2.1] - 2026-12-24

### Fixed
- Switched macOS wheel runner in `.github/workflows/release-pypi.yml` from `macos-14` to `macos-15`.

## [0.2.0] - 2026-12-24

### Added
- **PyPI Packaging (`tianji-mahjong`)**: Added `pyproject.toml` (`scikit-build-core` + `cibuildwheel`), console entrypoints (`tianji-mahjong` / `gymj-headless`), and GitHub Actions workflow `.github/workflows/release-pypi.yml` for Linux / macOS / Windows prebuilt wheels and sdist via PyPI Trusted Publishing.
- **Agent Skill (`skills/tianji-mahjong/SKILL.md`)**: Standard `SKILL.md` package installable via `npx skills add halfgodxzc/TianJi_Infra`.

### Fixed
- Restricted GCC-only `--param=ggc-min-*` flags in `CMakeLists.txt` to `GNU` so Clang/macOS builds cleanly.

## [0.1.2] - 2026-12-24

### Added
- **Single-Tile Hand Rule (`DanZhang`, 3 fan / 15 pts)**: Added C++ scoring (`FanType::DanZhang`, `HuFeatures::is_single_tile`), Python bindings (`FanType.DAN_ZHANG`), unit tests, and bilingual rulebook documentation for four-meld hands leaving a single concealed tile before winning.

### Changed
- Rewrote `README.md` and `README.en.md` in a plain, restrained engineering style with clearer problem framing relative to Riichi Mahjong environments.

## [0.1.0] - 2026-12-24

### Added
- **C++17 Core Engine (`libgy`)**: Complete 4-player zero-sum Guiyang Catch-Chicken Mahjong (贵阳捉鸡麻将) rules, shanten/effective-draw/agari algorithms, 5-category zero-sum ledger (hu, chicken, responsibility chicken, bean, cha-jiao), partial-observation & action encoders, and `pybind11` `_gymj` bindings.
- **23 C++ Unit Test Suites**: Full coverage of agari, shanten, effective draws, flush progress, wall, arena, scoring, chicken attribution, beans, round settlement, and encoders.
- **Headless LLM Protocol (`gymj.headless`)**:
  - Strictly partial-observation self-contained JSON snapshots (~2.3 KB/step) with Just-in-Time risk/action tags (`CHONGFENG_CANDIDATE`, `CAPTURE_RESPONSIBILITY_CHICKEN`, `WIN_HAND`, `DECLARE_READY_LOCK`).
  - Auto-generated engine-accurate System Prompt rulebook (`python -m gymj.headless rules`).
  - Stateless `<1 KB` deterministic replay CLI (`new` / `act`) and interactive JSONL streaming (`play`).
- **Multi-LLM Duplicate Arena (`gymj.headless arena`)**:
  - Zero-dependency pure-stdlib OpenAI-compatible HTTP client (`OpenAICompatPlayer`) with robust JSON parsing, retry, safe fallback, and latency/token accounting.
  - 4-way duplicate seat rotation per wall seed, concurrent tables (`--workers`), Markdown/JSON leaderboards, and full JSONL replay traces.
  - Pluggable `ArenaPlayer` interface, built-in `ShantenTeacher` / `RandomPlayer` baselines, and 12 Python unit tests.
- **Documentation & Licensing**: Bilingual `README.md` / `README.en.md`, exact engine rulebooks (`docs/guiyang_rules.md` / `.en.md`), GitHub Actions CI, and `MIT + NO CLAUDE License (MITNC-1.0)`.
