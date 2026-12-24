#pragma once

#include <cstdint>
#include <vector>
#include <string>

namespace GYMJ {

    // ==========================================
    // 基础元素定义
    // ==========================================
    struct Tile {
        uint8_t id; // 0-26 (万、筒、条)
        inline uint8_t suit() const { return id / 9; }
        inline uint8_t rank() const { return (id % 9) + 1; }
        bool operator==(const Tile& other) const { return id == other.id; }
        bool operator!=(const Tile& other) const { return id != other.id; }
    };

    enum class ActionType : uint8_t {
        Kakan,
        Draw,
        Pass,       // 过
        Discard,    // 打牌
        Pon,        // 碰
        AnKan,      // 暗杠 (闷豆)
        Daiminkan,     // 明杠 (大明杠/爬坡豆)
        Tsumo,      // 自摸
        Ron,        // 点炮
        DeclareReady
    };

    struct Action {
        ActionType type;
        uint8_t actor;      // 谁执行的动作
        Tile tile;          // 操作的牌
        uint8_t target;     // 针对谁 (0-3)，没有则填自己的 actor id
    };

    enum class MeldType : uint8_t { Pon, AnKan, Kakan, Daiminkan };

    struct Meld {
        MeldType type;
        Tile tile;
        uint8_t source; 
    };

    // ==========================================
    // 核心玩家状态类
    // ==========================================
    class PlayerState {
    public:
        uint8_t player_id; 
        
        // 1. 基础事实数据 (Ground Truth)
        uint8_t tehai[27] = {0};            
        std::vector<Tile> kawa[4];          
        std::vector<Meld> melds;            
        
        bool is_zeren_ji = false;           
        std::vector<Tile> ji_tiles;         

        // 2. 算力缓存区 (加速 PPO 张量生成)
        int8_t shanten = 14;                
        bool waits[27] = {false};           

        // 构造函数
        explicit PlayerState(uint8_t id) : player_id(id) {}

        // 3. 核心驱动接口
        void apply_action(const Action& action);
        std::string brief_info() const;

        // ==========================================
        // 4. 合法动作生成器 (AI 的核心探测雷达)
        // ==========================================
        
        // 场景 A：轮到我摸牌了，我能干嘛？(打牌、暗杠、加杠、自摸)
        // is_drawn 标记这张牌是不是刚摸上来的
        std::vector<Action> get_legal_actions_on_draw(Tile drawn_tile);

        // 场景 B：别人打了一张牌，我能干嘛？(碰、明杠、点炮胡、过)
        std::vector<Action> get_legal_actions_on_opponent_discard(uint8_t opponent_id, Tile discarded_tile);

    private:
        // 私有辅助函数
        void update_cache();
    };

} // namespace GYMJ
