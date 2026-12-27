# -*- coding: utf-8 -*-
# 虚生桌宠 · 独有归属标记：2xY · 王＆李 · yanwu_5751@qq.com · XSPET-OWNER-20261227-1FCDE3658F645F50B85CE39E93B76B39
"""生命与死亡系统：严格按现实时间戳结算，不按帧累加。

规则（数值固定）：
- 初始健康 100、上限 100、复活币 5。
- 亲密度为 0（且曾经有过亲密度）进入 dying，每满 86400 秒健康 −1。
- 健康降到 1 停止，进入 fakedead，等待复活币。
- 亲密度 >0 立即停止掉血。
- 复活消耗 1 个复活币：上限永久 −20，健康 = 新上限的一半，亲密度 = max_ever；
  上限为 0 时进入 grave（第 5 次使用复活币）。复活币总共 5 个，用完后不补充、无免费入口。
- 只要健康低于当前上限，每满 3600 秒 +1，封顶上限（不限是否复活过）；
  暖棉窝等道具通过 recovery_multiplier 提高恢复速度。
- 熬夜：0 点到 6 点之间仍在活动，当天首次结算健康 −1（健康不低于 20）。
"""
from __future__ import annotations

from datetime import datetime

STATUS_HEALTHY = "healthy"
STATUS_DYING = "dying"
STATUS_FAKEDEAD = "fakedead"
STATUS_GRAVE = "grave"
STATUSES = (STATUS_HEALTHY, STATUS_DYING, STATUS_FAKEDEAD, STATUS_GRAVE)

INITIAL_HEALTH = 100
INITIAL_HEALTH_MAX = 100
INITIAL_REVIVE_COINS = 5
HEALTH_MAX_STEP = 20
DECAY_PERIOD_SECONDS = 86400
RECOVER_PERIOD_SECONDS = 3600
MAX_REVIVE_COUNT = 5

# 熬夜扣健康：0:00~5:59 仍在活动，每天扣 1 点，健康不低于 20。
LATE_NIGHT_START_HOUR = 0
LATE_NIGHT_END_HOUR = 6
LATE_NIGHT_PENALTY = 1
LATE_NIGHT_FLOOR = 20


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _clamp(value, default: int, minimum: int, maximum: int | None = None) -> int:
    number = _as_int(value, default)
    if number < minimum:
        number = minimum
    if maximum is not None and number > maximum:
        number = maximum
    return number


def _intimacy_value(value) -> float:
    """亲密度用 0.5 步进的浮点数，范围 [0, 100]。"""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        number = 0.0
    if number != number:
        number = 0.0
    number = max(0.0, min(100.0, number))
    return round(number * 2.0) / 2.0


class LifeSystem:
    """操作 pet_save 字典中的 life / intimacy 部分。

    传入的 ``save`` 是已经过 ``core.storage.normalize_pet_save`` 规范化的字典；
    本类只修改字典，不负责落盘。
    """

    def __init__(self, save: dict):
        if not isinstance(save, dict):
            raise TypeError("save 必须是字典")
        life = save.get("life")
        intimacy = save.get("intimacy")
        if not isinstance(life, dict) or not isinstance(intimacy, dict):
            raise ValueError("save 缺少 life / intimacy 字段")
        self._save = save
        self._life = life
        self._intimacy = intimacy

    # ---------------- 读取 ----------------
    def status(self) -> str:
        return str(self._life.get("status", STATUS_HEALTHY))

    def health(self) -> int:
        return _as_int(self._life.get("health"), 0)

    def health_max(self) -> int:
        return _as_int(self._life.get("health_max"), 0)

    def revive_coins(self) -> int:
        return _as_int(self._life.get("revive_coins"), 0)

    def revive_count(self) -> int:
        return _as_int(self._life.get("revive_count"), 0)

    # ---------------- 规范化（读取/容错） ----------------
    def normalize(self, now: int | None = None) -> "LifeSystem":
        """把字段收敛到合法范围；不改变符合规则的正常值。"""
        life = self._life
        intimacy = self._intimacy

        health_max = _clamp(life.get("health_max"), INITIAL_HEALTH_MAX, 0, 100)
        health = _clamp(life.get("health"), health_max, 0, health_max)
        coins = _clamp(life.get("revive_coins"), INITIAL_REVIVE_COINS, 0)
        count = _clamp(life.get("revive_count"), 0, 0, MAX_REVIVE_COUNT)
        status = life.get("status")
        if status not in STATUSES:
            status = STATUS_HEALTHY
        reset_anchor = False

        current = _intimacy_value(intimacy.get("current", 0.0))
        max_ever = _intimacy_value(intimacy.get("max_ever", 0.0))
        if max_ever < current:
            max_ever = current

        if status == STATUS_GRAVE or health_max <= 0:
            status = STATUS_GRAVE
            health_max = 0
            health = 0
        elif status == STATUS_FAKEDEAD:
            health = 1
        else:
            if health < 1:
                health = 1
            if health > health_max:
                health = health_max
            if health <= 1:
                status = STATUS_FAKEDEAD
                health = 1
            elif status == STATUS_DYING and current > 0:
                status = STATUS_HEALTHY
                reset_anchor = True
            elif status == STATUS_HEALTHY and current <= 0 and max_ever > 0:
                # 存档里出现“曾经有过亲密度、现在为 0，但状态还是 healthy”的
                # 不一致数据时，按规则恢复为 dying；不追溯结算旧时间。
                status = STATUS_DYING
                reset_anchor = True

        life["health"] = health
        life["health_max"] = health_max
        life["revive_coins"] = coins
        life["revive_count"] = count
        life["status"] = status
        intimacy["current"] = current
        intimacy["max_ever"] = max_ever

        last_check = _as_int(life.get("last_check_time"), 0)
        if now is not None:
            now = int(now)
            if last_check <= 0 or last_check > now or reset_anchor:
                last_check = now
        if last_check < 0:
            last_check = 0
        life["last_check_time"] = last_check
        late_day = _as_int(life.get("last_late_night_day"), 0)
        life["last_late_night_day"] = late_day if late_day > 0 else 0
        return self

    # ---------------- 结算 ----------------
    def settle(self, now: int, consume_ward=None, recovery_multiplier=1) -> None:
        """按现实时间结算健康；可反复调用，不依赖程序一直运行。

        只推进“已完整结算的周期”，不足一天/一小时的部分留在 last_check_time
        中，避免频繁刷新把零头时间吃掉。

        ``consume_ward`` 是可选回调：当确实发生健康衰减时调用一次，
        返回 True 表示消耗一层护佑（抵挡这次衰减/临界状态）。
        ``recovery_multiplier`` 是恢复道具提供的倍率（至少 1，默认 1 不改变旧行为）。
        """
        now = int(now)
        life = self._life
        anchor = _as_int(life.get("last_check_time"), 0)
        if anchor <= 0 or anchor > now:
            life["last_check_time"] = now
            return

        status = self.status()
        if status in (STATUS_GRAVE, STATUS_FAKEDEAD):
            life["last_check_time"] = now
            return

        current = _intimacy_value(self._intimacy.get("current", 0.0))
        max_ever = _intimacy_value(self._intimacy.get("max_ever", 0.0))

        if status == STATUS_DYING:
            if current > 0:
                # 亲密度已经恢复正值，立即停止掉血。
                life["status"] = STATUS_HEALTHY
                life["last_check_time"] = now
                return
            elapsed = now - anchor
            days = elapsed // DECAY_PERIOD_SECONDS
            if days <= 0:
                return
            health = _as_int(life.get("health"), 1)
            days_int = int(days)
            ward_used = False
            if days_int > 0 and callable(consume_ward):
                try:
                    ward_used = bool(consume_ward())
                except Exception:
                    ward_used = False
            if ward_used:
                # 护佑抵挡“一次衰减/进入临界状态”：若不致命，少掉 1 点健康；
                # 若按原结算会掉到 1 或以下，则把伙伴留在安全线以上（健康 2），
                # 并消耗这一层护佑。
                raw_new = max(1, health - days_int)
                if raw_new <= 1:
                    life["health"] = 2
                    life["status"] = STATUS_DYING
                    life["last_check_time"] = now
                else:
                    life["health"] = min(health, raw_new + 1)
                    life["last_check_time"] = anchor + days_int * DECAY_PERIOD_SECONDS
                return
            health = max(1, health - days_int)
            if health <= 1:
                life["health"] = 1
                life["status"] = STATUS_FAKEDEAD
                life["last_check_time"] = now
            else:
                life["health"] = health
                life["last_check_time"] = anchor + days_int * DECAY_PERIOD_SECONDS
            return

        # healthy
        if current <= 0 and max_ever > 0:
            life["status"] = STATUS_DYING
            life["last_check_time"] = now
            return

        health = _as_int(life.get("health"), 0)
        health_max = _as_int(life.get("health_max"), 0)
        if 0 < health < health_max:
            hours = int((now - anchor) // RECOVER_PERIOD_SECONDS)
            if hours > 0:
                try:
                    recovery_multiplier = max(1, min(10, int(recovery_multiplier)))
                except (TypeError, ValueError, OverflowError):
                    recovery_multiplier = 1
                health = min(health_max, health + hours * recovery_multiplier)
                life["health"] = health
                if health >= health_max:
                    life["last_check_time"] = now
                else:
                    life["last_check_time"] = anchor + hours * RECOVER_PERIOD_SECONDS
        else:
            life["last_check_time"] = now

        # 熬夜：0~6 点仍在活动，当天首次结算扣 1 点（放在恢复之后，避免被同轮恢复抵消）
        self._apply_late_night(now)

    def _apply_late_night(self, now: int) -> bool:
        """熬夜惩罚：0:00~5:59 有活动，每个自然日扣 1 点健康（不低于 20）。

        只在 healthy 时生效；已经 dying 时本来就在每天掉血，不再叠加。
        """
        if self.status() != STATUS_HEALTHY:
            return False
        try:
            moment = datetime.fromtimestamp(int(now))
        except (OverflowError, OSError, ValueError):
            return False
        if not (LATE_NIGHT_START_HOUR <= moment.hour < LATE_NIGHT_END_HOUR):
            return False
        today = moment.date().toordinal()
        life = self._life
        if _as_int(life.get("last_late_night_day"), 0) >= today:
            return False
        life["last_late_night_day"] = today
        health = _as_int(life.get("health"), 0)
        if health <= LATE_NIGHT_FLOOR:
            return False
        life["health"] = max(LATE_NIGHT_FLOOR, health - LATE_NIGHT_PENALTY)
        return True

    # ---------------- 亲密度变化后的状态联动 ----------------
    def after_intimacy_change(self, now: int) -> None:
        """亲密度被修改后调用：处理 dying <-> healthy，并保证 max_ever 更新。"""
        now = int(now)
        life = self._life
        intimacy = self._intimacy
        current = _intimacy_value(intimacy.get("current", 0.0))
        max_ever = _intimacy_value(intimacy.get("max_ever", 0.0))
        if current > max_ever:
            max_ever = current
        intimacy["current"] = current
        intimacy["max_ever"] = max_ever

        status = self.status()
        if status in (STATUS_FAKEDEAD, STATUS_GRAVE):
            if status == STATUS_FAKEDEAD:
                life["last_check_time"] = now
            return

        if current > 0:
            if status == STATUS_DYING:
                life["status"] = STATUS_HEALTHY
                life["last_check_time"] = now
            # healthy 时不动锚点：保留复活后每小时恢复的零头时间。
            return

        if status == STATUS_HEALTHY and max_ever > 0:
            life["status"] = STATUS_DYING
            life["last_check_time"] = now
        # 已经是 dying 时继续沿用原锚点，避免反复互动重置掉血周期。

    # ---------------- 复活 ----------------
    def revive(self, now: int) -> bool:
        """消耗 1 个复活币复活；仅 fakedead 可成功。"""
        now = int(now)
        life = self._life
        intimacy = self._intimacy
        if self.status() != STATUS_FAKEDEAD:
            return False
        coins = _as_int(life.get("revive_coins"), 0)
        if coins <= 0:
            return False

        life["revive_coins"] = coins - 1
        life["revive_count"] = _as_int(life.get("revive_count"), 0) + 1
        max_ever = _intimacy_value(intimacy.get("max_ever", 0.0))
        intimacy["current"] = max_ever
        intimacy["max_ever"] = max_ever

        old_max = max(0, _as_int(life.get("health_max"), 0))
        new_max = max(0, old_max - HEALTH_MAX_STEP)
        if new_max <= 0:
            life["health_max"] = 0
            life["health"] = 0
            life["status"] = STATUS_GRAVE
            life["last_check_time"] = now
            return True

        life["health_max"] = new_max
        life["health"] = new_max // 2
        life["status"] = STATUS_HEALTHY if max_ever > 0 else STATUS_DYING
        life["last_check_time"] = now
        return True

    def add_revive_coins(self, count: int = 1) -> int:
        """显式增加复活币的钩子（负数忽略）。

        按定稿规则，正常玩法里没有任何补充途径——复活币总量 5 个、用完不补，
        这里只留给自测与后续可能的活动扩展使用。
        """
        add = max(0, _as_int(count, 0))
        self._life["revive_coins"] = _as_int(self._life.get("revive_coins"), 0) + add
        return self._life["revive_coins"]


def _self_test() -> None:
    """最小自测：离线时间戳结算、假死、复活、第 5 次坟墓。"""
    from .storage import default_pet_save

    now = 1_700_000_000

    def make_save():
        save = default_pet_save()
        save["life"]["last_check_time"] = now
        return save

    # 1) 初始值
    save = make_save()
    life = LifeSystem(save)
    life.normalize(now)
    life.settle(now)
    assert life.health() == 100 and life.health_max() == 100
    assert life.revive_coins() == 5 and life.status() == STATUS_HEALTHY

    # 1b) 没复活过也能恢复：健康 60/100 过 5 小时回到 65
    save = make_save()
    save["life"]["health"] = 60
    save["life"]["last_check_time"] = now - 5 * RECOVER_PERIOD_SECONDS
    life = LifeSystem(save)
    life.settle(now)
    assert life.health() == 65, life.health()

    # 2) 亲密度清零 -> dying；3 天后掉 3 点
    save = make_save()
    save["intimacy"].update({"current": 0, "max_ever": 10})
    save["life"]["status"] = STATUS_DYING
    save["life"]["last_check_time"] = now - 3 * DECAY_PERIOD_SECONDS
    life = LifeSystem(save)
    life.settle(now)
    assert life.health() == 97 and life.status() == STATUS_DYING

    # 3) 健康最低停在 1，进入假死
    save = make_save()
    save["intimacy"].update({"current": 0, "max_ever": 10})
    save["life"].update({"health": 3, "status": STATUS_DYING,
                         "last_check_time": now - 5 * DECAY_PERIOD_SECONDS})
    life = LifeSystem(save)
    life.settle(now)
    assert life.health() == 1 and life.status() == STATUS_FAKEDEAD
    life.settle(now + 100 * DECAY_PERIOD_SECONDS)
    assert life.health() == 1 and life.status() == STATUS_FAKEDEAD

    # 4) 亲密度 >0 立即停止掉血
    save = make_save()
    save["intimacy"].update({"current": 0, "max_ever": 10})
    save["life"].update({"health": 50, "status": STATUS_DYING,
                         "last_check_time": now - 5 * DECAY_PERIOD_SECONDS})
    life = LifeSystem(save)
    life.settle(now)
    assert life.health() == 45
    save["intimacy"]["current"] = 1
    life.after_intimacy_change(now)
    assert life.status() == STATUS_HEALTHY
    # 健康没满就按小时恢复：30 天足够回到上限
    life.settle(now + 30 * DECAY_PERIOD_SECONDS)
    assert life.health() == 100

    # 5) 复活：上限 80、健康 40、亲密度 max_ever、每小时 +1
    save = make_save()
    save["intimacy"].update({"current": 0, "max_ever": 20})
    save["life"].update({"health": 1, "status": STATUS_FAKEDEAD,
                         "last_check_time": now})
    life = LifeSystem(save)
    assert life.revive(now) is True
    assert life.health_max() == 80 and life.health() == 40
    assert save["intimacy"]["current"] == 20
    assert life.revive_coins() == 4 and life.revive_count() == 1
    assert life.status() == STATUS_HEALTHY
    life.settle(now + 10 * RECOVER_PERIOD_SECONDS)
    assert life.health() == 50

    # 6) 上限序列 100→80→60→40→20→0，第 5 次复活进入坟墓
    save = make_save()
    save["intimacy"].update({"current": 10, "max_ever": 10})
    life = LifeSystem(save)
    expected_max = [80, 60, 40, 20, 0]
    for index, expect in enumerate(expected_max):
        save["life"]["health"] = 1
        save["life"]["status"] = STATUS_FAKEDEAD
        save["life"]["revive_coins"] = 1
        assert life.revive(now + index) is True
        assert life.health_max() == expect, (life.health_max(), expect)
        if expect == 0:
            assert life.status() == STATUS_GRAVE and life.health() == 0
        else:
            assert life.health() == expect // 2
            assert life.status() == STATUS_HEALTHY

    # 7) 无复活币失败、非假死失败
    save = make_save()
    save["life"].update({"health": 1, "status": STATUS_FAKEDEAD, "revive_coins": 0})
    life = LifeSystem(save)
    assert life.revive(now) is False
    save["life"]["revive_coins"] = 1
    save["life"]["status"] = STATUS_HEALTHY
    assert life.revive(now) is False

    print("life self-test ok")


if __name__ == "__main__":
    _self_test()
