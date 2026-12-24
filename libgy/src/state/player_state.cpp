#include "player_state.h"

namespace GYMJ {

    // 场景 A：我自己摸了一张牌，能做哪些动作？
    std::vector<Action> PlayerState::get_legal_actions_on_draw(Tile drawn_tile) {
        std::vector<Action> actions;
        
        // 1. 基本操作：打牌 (手牌中数量 > 0 的都可以打)
        // 如果手里加上刚摸的牌有 14 张，所有的非 0 牌都是合法打出项
        for (uint8_t i = 0; i < 27; ++i) {
            if (tehai[i] > 0) {
                actions.push_back({ActionType::Discard, player_id, Tile{i}, player_id});
            }
        }

        // 2. 检查自摸胡牌
        // shanten == 0 代表下叫(听牌)，waits 里存了听哪些牌
        if (shanten == -1) {
            actions.push_back({ActionType::Tsumo, player_id, drawn_tile, player_id});
        }

        // 3. 检查暗杠 (闷豆)：手里必须有 4 张一样的牌
        for (uint8_t i = 0; i < 27; ++i) {
            if (tehai[i] == 4) {
                actions.push_back({ActionType::AnKan, player_id, Tile{i}, player_id});
            }
        }

        // 4. 检查加杠 / 面下杠 / 爬坡豆
        // 遍历已经碰过的副露，如果手里有一张相同的牌，就能加杠
        for (const auto& meld : melds) {
            if (meld.type == MeldType::Pon && tehai[meld.tile.id] > 0) {
                actions.push_back({ActionType::Kakan, player_id, meld.tile, player_id});
            }
        }

        return actions;
    }

    // 场景 B：别人打了一张牌，我能干嘛？
    std::vector<Action> PlayerState::get_legal_actions_on_opponent_discard(uint8_t opponent_id, Tile discarded_tile) {
        std::vector<Action> actions;

        // 1. 任何人打牌，我都可以选择“过” (Pass)
        actions.push_back({ActionType::Pass, player_id, discarded_tile, opponent_id});

        if (shanten == 0 && waits[discarded_tile.id]) {
            
            // 校验条件 1：是否有通行证 (是否有明杠/暗杠，即“豆”)
            bool has_pass = false;
            for (const auto& m : melds) {
                if (m.type == MeldType::AnKan ||
                    m.type == MeldType::Kakan ||
                    m.type == MeldType::Daiminkan) {
                    has_pass = true;
                    break;
                }
            }

            // 校验条件 2：是否为大牌 (小七对、清一色、大对子)
            // 这需要调用一个评估函数（我们即将编写的算胡模块）
            // 注意：判断时要带上别人打出的那张牌 (discarded_tile) 一起算
            bool is_big_hand = HandEvaluator::check_big_hand(tehai, melds, discarded_tile);

            // 【核心修正】：有通行证，或者本身是大牌，才能允许点炮胡！
            if (has_pass || is_big_hand) {
                actions.push_back({ActionType::Ron, player_id, discarded_tile, opponent_id});
            }
        }

        // 3. 检查碰 (Pon)：手里必须有 2 张及以上相同的牌
        if (tehai[discarded_tile.id] >= 2) {
            actions.push_back({ActionType::Pon, player_id, discarded_tile, opponent_id});
        }

        // 4. 检查大明杠 (直杠)：手里必须有 3 张相同的牌
        if (tehai[discarded_tile.id] == 3) {
            actions.push_back({ActionType::Daiminkan, player_id, discarded_tile, opponent_id});
        }

        // 注意：贵阳麻将没有“吃”，所以逻辑到这里就结束了！
        return actions;
    }

} // namespace GYMJ
