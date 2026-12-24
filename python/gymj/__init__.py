"""TianJi Infra (gymj): High-performance C++17 Guiyang Mahjong engine & Headless LLM Arena."""
from __future__ import annotations

from ._gymj import *  # noqa: F401, F403
from .agent import Agent, RandomAgent
from .chongfeng import (
    FIXED_CHICKEN_TILE_IDS,
    ChongfengTracker,
)
from .demonstration import TeacherDecision, pack_action_ids
from .env import EnvState, GymjEnv, LegalMask, StepResult
from .reward import PLAYER_COUNT, RewardStep, RewardVector, ShantenRewardTracker
from .teacher import ShantenTeacher
from .trajectory import PackedLegalMask, pack_legal_mask
from . import headless

__all__ = [
    "Agent",
    "BA_TONG_TILE_ID",
    "ChongfengTracker",
    "EnvState",
    "FIXED_CHICKEN_TILE_IDS",
    "GymjEnv",
    "LegalMask",
    "PLAYER_COUNT",
    "PackedLegalMask",
    "RandomAgent",
    "RewardStep",
    "RewardVector",
    "ShantenRewardTracker",
    "ShantenTeacher",
    "StepResult",
    "TeacherDecision",
    "YAO_JI_TILE_ID",
    "headless",
    "pack_action_ids",
    "pack_legal_mask",
]
