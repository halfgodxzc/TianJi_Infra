#pragma once

#include "decision_feature_encoder.h"
#include <pybind11/numpy.h>
#include <algorithm>

namespace GymjPythonBindings {
namespace {
namespace py = pybind11;
constexpr int tiles = 27, summary_size = 33, channels = 21;
using Counts = std::array<int, tiles>;

// Reject implicit casts/copies: the caller owns the shared-memory buffers.
template<typename T>
T* output(const py::dict& views, const char* name, py::ssize_t rows,
          std::initializer_list<py::ssize_t> tail) {
    auto a = py::cast<py::array>(views[name]);
    if (!a.dtype().is(py::dtype::of<T>()) || !a.writeable() ||
        !(a.flags() & py::array::c_style) || a.ndim() != 1 + py::ssize_t(tail.size()) ||
        a.shape(0) < rows || !std::equal(tail.begin(), tail.end(), a.shape() + 1) ||
        reinterpret_cast<uintptr_t>(a.data()) % alignof(T)) {
        throw py::value_error(name);
    }
    return static_cast<T*>(a.mutable_data());
}

void write_hand(const GYMJ::RL::HandPatternFeatures& h, const Counts& hand,
                const Counts& visible, float* s, float* t) {
    s[0] = h.post_discard_state;
    for (int i = 0; i < 3; ++i) {
        const auto& r = h.routes[i];
        s[1+i] = (8-r.shanten)/9.f;
        s[4+i] = r.effective_draws.kinds/27.f;
        s[7+i] = r.effective_draws.copies/108.f;
        const auto& f = h.flushes[i];
        auto* p = s + 10 + 6*i;
        p[0] = (8-f.shanten)/9.f;
        p[1] = f.concealed_tiles/14.f;
        p[2] = f.off_suit_tiles/14.f;
        p[3] = f.meld_compatible;
        p[4] = f.effective_draws.kinds/9.f;
        p[5] = f.effective_draws.copies/36.f;
        s[28+i] = (h.best_flush_suit_mask >> i) & 1;
    }
    s[31] = h.live_wait_kinds/27.f;
    s[32] = h.live_wait_copies/108.f;
    for (int j = 0; j < tiles; ++j, t += channels) {
        t[0] = hand[j]/4.f;
        t[1] = visible[j]/4.f;
        t[2] = (4-visible[j])/4.f;
        for (int i = 0; i < 3; ++i) {
            t[3+i] = h.routes[i].effective_draws.remaining_by_tile[j]/4.f;
            t[6+i] = h.flushes[i].effective_draws.remaining_by_tile[j]/4.f;
        }
        t[9] = (h.shape_wait_mask >> j) & 1;
        t[10] = (h.live_wait_mask >> j) & 1;
        const auto& w = h.wait_values[j];
        for (int k = 0; k < 7; ++k) t[11+k] = (w.pattern_mask >> k) & 1;
        t[18] = w.base_fan/9.f;
        t[19] = w.base_hu_points/45.f;
        t[20] = w.remaining_copies/4.f;
    }
}

// The common tensorizer clears inactive candidate rows before calling this.
void fill_v4_hand_views(const py::sequence& decisions, const py::dict& views) {
    const py::ssize_t n = py::len(decisions);
    auto* hs = output<float>(views, "hand_summary", n, {summary_size});
    auto* ht = output<float>(views, "hand_tiles", n, {tiles, channels});
    auto* ds = output<float>(views, "discard_post_hand_summary", n, {tiles, summary_size});
    auto* dt = output<float>(views, "discard_post_hand_tiles", n, {tiles, tiles, channels});
    auto* ps = output<float>(views, "pon_follow_up_summary", n, {tiles, summary_size});
    auto* pt = output<float>(views, "pon_follow_up_tiles", n, {tiles, tiles, channels});
    auto* pm = output<bool>(views, "pon_follow_up_mask", n, {tiles});
    auto* players = output<float>(views, "player_tiles", n, {4, tiles, 4});
    auto* stats = output<float>(views, "player_summary", n, {4, 15});
    for (py::ssize_t row = 0; row < n; ++row) {
        const auto& d = decisions[row].cast<const GYMJ::RL::DecisionFeatureSet&>();
        Counts hand{}, visible{};
        for (int i = 0; i < 4; ++i) {
            const auto& p = d.public_state.players[i];
            for (int j = 0; j < tiles; ++j) {
                auto* v = players + ((row*4+i)*tiles+j)*4;
                v[0] = p.river_counts[j]/4.f;
                v[1] = p.called_discard_counts[j]/4.f;
                v[2] = p.meld_tile_counts[j]/4.f;
                v[3] = p.public_owned_tile_counts[j]/4.f;
                visible[j] += p.public_owned_tile_counts[j];
                if (!i) hand[j] = p.public_owned_tile_counts[j]-p.river_counts[j]-p.meld_tile_counts[j];
            }
            auto* s = stats + (row*4+i)*15;
            for (int k = 0; k < 4; ++k) s[k] = p.meld_type_counts[k]/4.f;
            for (int k = 0; k < 3; ++k) s[4+k] = p.bean_type_counts[k]/4.f;
            s[7] = p.discard_count/72.f;
            s[8] = p.meld_count/4.f;
            s[9] = p.fixed_chicken_count/8.f;
            s[10] = p.known_tenpai_status;
            s[11] = p.signed_fixed_chicken_count/8.f;
            s[12] = p.chongfeng_chicken_count;
            s[13] = p.responsibility_chicken_given_count;
            s[14] = p.responsibility_chicken_received_count/3.f;
        }
        write_hand(d.public_state.hand, hand, visible, hs+row*summary_size, ht+row*tiles*channels);
        int pon = -1;
        for (const auto& a : d.actions) {
            if (!a.legal) continue;
            const int j = a.semantics.tile;
            if (a.semantics.type == GYMJ::ActionType::Pon) pon = j;
            if (!a.post_hand_known) continue;
            const auto idx = row*tiles+j;
            --hand.at(j);
            write_hand(a.post_hand, hand, visible, ds+idx*summary_size, dt+idx*tiles*channels);
            ++hand[j];
        }
        const auto& follow = d.pon_follow_up;
        if (!follow.available) continue;
        hand.at(pon) -= 2;
        for (int j = 0; j < tiles; ++j) {
            if (!follow.discard_mask[j]) continue;
            const auto idx = row*tiles+j;
            pm[idx] = true;
            --hand[j];
            write_hand(follow.post_discard_hands[j], hand, visible, ps+idx*summary_size, pt+idx*tiles*channels);
            ++hand[j];
        }
    }
}
} // namespace
} // namespace GymjPythonBindings
