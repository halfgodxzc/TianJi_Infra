#include "bean_scoring.h"

#include <array>
#include <cassert>

namespace {

using Players = std::array<GYMJ::PlayerState, GYMJ::PLAYER_COUNT>;

Players make_players() {
    return {
        GYMJ::PlayerState(0),
        GYMJ::PlayerState(1),
        GYMJ::PlayerState(2),
        GYMJ::PlayerState(3),
    };
}

void assert_deltas(
    const GYMJ::BeanResult& result,
    const std::array<int, GYMJ::PLAYER_COUNT>& expected
) {
    assert(result.ledger.score_deltas() == expected);
    assert(result.ledger.net_total() == 0);
}

void test_jiao_ankan_is_paid_by_all_three_players() {
    using namespace GYMJ;
    auto players = make_players();
    players[1].melds[0].push_back({MeldType::AnKan, Tile{4}, 1});
    std::array<bool, PLAYER_COUNT> is_jiao{};
    is_jiao[1] = true;

    const auto result = BeanScoring::calculate(players, is_jiao);
    assert(result.items.size() == 1);
    assert(result.items.front().kind == BeanKind::AnKan);
    assert(result.ledger.transfers().size() == 3);
    assert_deltas(result, {-5, 15, -5, -5});
}

void test_no_jiao_kakan_pays_only_jiao_players() {
    using namespace GYMJ;
    auto players = make_players();
    players[2].melds[0].push_back({MeldType::Kakan, Tile{8}, 0});

    // Only P0 and P1 are jiao -> P2 pays 5 each to P0 and P1, 0 to non-jiao P3.
    std::array<bool, PLAYER_COUNT> is_jiao{true, true, false, false};
    auto result = BeanScoring::calculate(players, is_jiao);
    assert(result.items.front().kind == BeanKind::Kakan);
    assert(result.ledger.transfers().size() == 2);
    assert_deltas(result, {5, 5, -10, 0});

    // When nobody is jiao -> P2 pays 0.
    std::array<bool, PLAYER_COUNT> none_jiao{};
    result = BeanScoring::calculate(players, none_jiao);
    assert(result.ledger.transfers().empty());
    assert_deltas(result, {0, 0, 0, 0});
}

void test_daiminkan_only_settles_with_its_source() {
    using namespace GYMJ;
    auto players = make_players();
    players[3].melds[0].push_back({MeldType::Daiminkan, Tile{12}, 1});
    std::array<bool, PLAYER_COUNT> is_jiao{};
    is_jiao[3] = true;

    auto result = BeanScoring::calculate(players, is_jiao);
    assert(result.ledger.transfers().size() == 1);
    assert_deltas(result, {0, -5, 0, 5});

    // P3 is not jiao and source P1 is also not jiao -> 0 transfer.
    is_jiao[3] = false;
    result = BeanScoring::calculate(players, is_jiao);
    assert(result.ledger.transfers().empty());
    assert_deltas(result, {0, 0, 0, 0});

    // P3 is not jiao and source P1 IS jiao -> P3 pays 5 to P1.
    is_jiao[1] = true;
    result = BeanScoring::calculate(players, is_jiao);
    assert(result.ledger.transfers().size() == 1);
    assert_deltas(result, {0, 5, 0, -5});
}

void test_beans_accumulate_and_pon_is_ignored() {
    using namespace GYMJ;
    auto players = make_players();
    players[0].melds[0].push_back({MeldType::Pon, Tile{1}, 2});
    players[0].melds[0].push_back({MeldType::AnKan, Tile{2}, 0});
    players[0].melds[0].push_back({MeldType::Kakan, Tile{3}, 2});
    std::array<bool, PLAYER_COUNT> is_jiao{};
    is_jiao[0] = true;

    const auto result = BeanScoring::calculate(players, is_jiao);
    assert(result.items.size() == 2);
    assert(result.ledger.transfers().size() == 6);
    assert_deltas(result, {30, -10, -10, -10});
}

void test_exhaustive_draw_penalizes_only_non_jiao_kans() {
    using namespace GYMJ;
    auto players = make_players();
    // P0 is jiao and has AnKan -> should NOT collect any bean on exhaustive draw
    players[0].melds[0].push_back({MeldType::AnKan, Tile{1}, 0});
    // P2 is NOT jiao and has:
    // - AnKan -> pays 5 to each jiao player (P0, P1) => -10
    // - Kakan -> pays 5 to each jiao player (P0, P1) => -10
    // - Daiminkan from jiao P0 -> pays 5 ONLY to P0 => -5
    // - Daiminkan from non-jiao P3 -> pays 0
    players[2].melds[0].push_back({MeldType::AnKan, Tile{2}, 2});
    players[2].melds[0].push_back({MeldType::Kakan, Tile{3}, 0});
    players[2].melds[0].push_back({MeldType::Daiminkan, Tile{4}, 0});
    players[2].melds[0].push_back({MeldType::Daiminkan, Tile{5}, 3});

    std::array<bool, PLAYER_COUNT> is_jiao{true, true, false, false};
    const auto result = BeanScoring::calculate_exhaustive_draw(players, is_jiao);
    assert(result.items.size() == 4);
    assert(result.ledger.transfers().size() == 5);
    assert_deltas(result, {15, 10, -25, 0});

    // When all 4 players are non-jiao, exhaustive draw settles zero beans
    std::array<bool, PLAYER_COUNT> none_jiao{};
    const auto zero_result = BeanScoring::calculate_exhaustive_draw(players, none_jiao);
    assert(zero_result.ledger.transfers().empty());
    assert_deltas(zero_result, {0, 0, 0, 0});
}

void test_burned_player_beans_follow_jiao_and_receive_rules() {
    using namespace GYMJ;
    auto players = make_players();
    // P0 has AnKan + Kakan + Daiminkan (from P2), and is burned by hot cannon.
    players[0].melds[0].push_back({MeldType::AnKan, Tile{1}, 0});
    players[0].melds[0].push_back({MeldType::Kakan, Tile{2}, 1});
    players[0].melds[0].push_back({MeldType::Daiminkan, Tile{3}, 2});
    // P1 is NOT burned and has an AnKan (with jiao) -> still collects from P0, P2, P3.
    players[1].melds[0].push_back({MeldType::AnKan, Tile{4}, 1});
    // P2 is NOT jiao and has an AnKan -> reverse-pays ONLY jiao & non-burned players (P1).
    players[2].melds[0].push_back({MeldType::AnKan, Tile{5}, 2});

    std::array<bool, PLAYER_COUNT> burned{true, false, false, false};

    // Case 1: burned P0 IS jiao -> P0's 3 kans are burned (0),
    // P0 STILL pays P1's AnKan (-5), and P0 CANNOT receive P2's reverse AnKan.
    // P2's reverse AnKan pays ONLY P1 (+5 to P1, -5 from P2).
    std::array<bool, PLAYER_COUNT> is_jiao{true, true, false, false};
    auto result = BeanScoring::calculate(players, is_jiao, burned);
    assert(result.items.size() == 5);
    assert(result.items[0].is_burned);
    assert(result.items[1].is_burned);
    assert(result.items[2].is_burned);
    assert(!result.items[3].is_burned);
    assert(!result.items[4].is_burned);
    assert(result.ledger.transfers().size() == 4);
    assert_deltas(result, {-5, 20, -10, -5});

    // Case 2: burned P0 is NOT jiao -> P0's kans are NOT burned-to-zero;
    // P0's AnKan and Kakan reverse-pay ONLY jiao & non-burned players (P1: +10, P0: -10);
    // P0's Daiminkan from non-jiao P2 pays 0;
    // P1's AnKan collects +15 (-5 each); P2's reverse AnKan pays P1 (+5, P2 -5).
    is_jiao[0] = false;
    result = BeanScoring::calculate(players, is_jiao, burned);
    assert(!result.items[0].is_burned);
    assert(!result.items[1].is_burned);
    assert(!result.items[2].is_burned);
    assert(result.ledger.transfers().size() == 6);
    assert_deltas(result, {-15, 30, -10, -5});
}

} // namespace

int main() {
    test_jiao_ankan_is_paid_by_all_three_players();
    test_no_jiao_kakan_pays_only_jiao_players();
    test_daiminkan_only_settles_with_its_source();
    test_beans_accumulate_and_pon_is_ignored();
    test_exhaustive_draw_penalizes_only_non_jiao_kans();
    test_burned_player_beans_follow_jiao_and_receive_rules();
    return 0;
}
