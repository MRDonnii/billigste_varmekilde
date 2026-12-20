"""Unit tests for HeatPumpController safety, hysteresis, and manual override."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from custom_components.billigste_varmekilde.controller import (
    ControlConfig,
    HeatPumpController,
    UnitState,
    compute_target_temperature,
)


def test_compute_target_temperature_limits() -> None:
    # Normal mode: room 21.0 + lead 0.5 = 21.5
    assert (
        compute_target_temperature(
            room_target=21.0,
            default_target=21.0,
            lead_kelvin=0.5,
            preheat_kelvin=0.5,
            preheat_active=False,
            is_vacation=False,
            max_target_temp=26.0,
        )
        == 21.5
    )

    # Preheat adds extra kelvin
    assert (
        compute_target_temperature(
            room_target=21.0,
            default_target=21.0,
            lead_kelvin=0.5,
            preheat_kelvin=0.5,
            preheat_active=True,
            is_vacation=False,
            max_target_temp=26.0,
        )
        == 22.0
    )

    # Vacation strips lead and preheat
    assert (
        compute_target_temperature(
            room_target=18.0,
            default_target=21.0,
            lead_kelvin=1.0,
            preheat_kelvin=1.0,
            preheat_active=True,
            is_vacation=True,
            max_target_temp=26.0,
        )
        == 18.0
    )

    # Capped at max_target_temp and base + 1.5 K
    assert (
        compute_target_temperature(
            room_target=25.5,
            default_target=21.0,
            lead_kelvin=1.0,
            preheat_kelvin=1.0,
            preheat_active=True,
            is_vacation=False,
            max_target_temp=26.0,
        )
        == 26.0
    )


def test_controller_time_hysteresis_and_ownership() -> None:
    ctrl = HeatPumpController()
    cfg = ControlConfig(min_on_delay_minutes=10, min_off_delay_minutes=15)
    t0 = datetime(2026, 11, 10, 10, 0, tzinfo=UTC)

    unit_off = [
        UnitState(
            entity_id="climate.hp_living",
            hvac_mode="off",
            current_target_temp=20.0,
            room_hvac_mode="heat",
            room_target_temp=21.0,
        )
    ]

    # At t0 preference becomes True -> must wait 10 minutes
    assert (
        ctrl.evaluate(
            auto_enabled=True,
            heat_pump_preferred=True,
            preheat_active=False,
            is_vacation=False,
            units=unit_off,
            config=cfg,
            now=t0,
        )
        == []
    )

    # At t0 + 9 min -> still waiting
    assert (
        ctrl.evaluate(
            auto_enabled=True,
            heat_pump_preferred=True,
            preheat_active=False,
            is_vacation=False,
            units=unit_off,
            config=cfg,
            now=t0 + timedelta(minutes=9),
        )
        == []
    )

    # At t0 + 10 min -> turns on
    actions = ctrl.evaluate(
        auto_enabled=True,
        heat_pump_preferred=True,
        preheat_active=False,
        is_vacation=False,
        units=unit_off,
        config=cfg,
        now=t0 + timedelta(minutes=10),
    )
    assert len(actions) == 1
    assert actions[0].action == "turn_on"
    assert actions[0].target_temp == 21.5
    assert "climate.hp_living" in ctrl.managed_units

    # Now unit is heating; preference flips False -> must wait 15 min off-delay
    unit_on = [
        UnitState(
            entity_id="climate.hp_living",
            hvac_mode="heat",
            current_target_temp=21.5,
            room_hvac_mode="heat",
            room_target_temp=21.0,
        )
    ]
    t_flip = t0 + timedelta(minutes=20)
    assert (
        ctrl.evaluate(
            auto_enabled=True,
            heat_pump_preferred=False,
            preheat_active=False,
            is_vacation=False,
            units=unit_on,
            config=cfg,
            now=t_flip,
        )
        == []
    )
    assert (
        ctrl.evaluate(
            auto_enabled=True,
            heat_pump_preferred=False,
            preheat_active=False,
            is_vacation=False,
            units=unit_on,
            config=cfg,
            now=t_flip + timedelta(minutes=14),
        )
        == []
    )

    # At +15 min -> turns off and releases ownership
    off_actions = ctrl.evaluate(
        auto_enabled=True,
        heat_pump_preferred=False,
        preheat_active=False,
        is_vacation=False,
        units=unit_on,
        config=cfg,
        now=t_flip + timedelta(minutes=15),
    )
    assert len(off_actions) == 1
    assert off_actions[0].action == "turn_off"
    assert "climate.hp_living" not in ctrl.managed_units


def test_controller_does_not_turn_off_unmanaged_or_open_window() -> None:
    ctrl = HeatPumpController()
    cfg = ControlConfig(min_on_delay_minutes=0, min_off_delay_minutes=0)
    now = datetime(2026, 11, 10, 10, 0, tzinfo=UTC)

    # Already running heat pump that we did NOT turn on -> never turned off
    unit_already_on = [UnitState(entity_id="climate.hp_1", hvac_mode="heat", current_target_temp=22.0)]
    assert (
        ctrl.evaluate(
            auto_enabled=True,
            heat_pump_preferred=False,
            preheat_active=False,
            is_vacation=False,
            units=unit_already_on,
            config=cfg,
            now=now,
        )
        == []
    )

    # Open door/window blocks turn_on
    unit_door_open = [
        UnitState(entity_id="climate.hp_1", hvac_mode="off", current_target_temp=20.0, door_or_window_open=True)
    ]
    assert (
        ctrl.evaluate(
            auto_enabled=True,
            heat_pump_preferred=True,
            preheat_active=False,
            is_vacation=False,
            units=unit_door_open,
            config=cfg,
            now=now,
        )
        == []
    )


def test_controller_manual_override_pause_and_clear() -> None:
    ctrl = HeatPumpController()
    cfg = ControlConfig(min_on_delay_minutes=0, min_off_delay_minutes=0, manual_pause_minutes=180)
    now = datetime(2026, 11, 10, 10, 0, tzinfo=UTC)

    ctrl.register_manual_override("climate.hp_1", now, 180)
    assert ctrl.is_paused("climate.hp_1", now + timedelta(minutes=60)) is True

    unit_off = [UnitState(entity_id="climate.hp_1", hvac_mode="off", current_target_temp=20.0)]
    assert (
        ctrl.evaluate(
            auto_enabled=True,
            heat_pump_preferred=True,
            preheat_active=False,
            is_vacation=False,
            units=unit_off,
            config=cfg,
            now=now + timedelta(minutes=60),
        )
        == []
    )

    # Clearing pause allows taking control again
    assert ctrl.clear_pause("climate.hp_1") == ["climate.hp_1"]
    actions = ctrl.evaluate(
        auto_enabled=True,
        heat_pump_preferred=True,
        preheat_active=False,
        is_vacation=False,
        units=unit_off,
        config=cfg,
        now=now + timedelta(minutes=61),
    )
    assert len(actions) == 1
    assert actions[0].action == "turn_on"
