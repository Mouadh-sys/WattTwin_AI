(* WattTwin line controller. The release pulse is held 3 scans (30 ms) so the 60 Hz physics step never misses it. Phase: 0 STANDBY, 1 IDLE, 2 ACTIVE, 3 STARTUP. One box is released per feed interval; the interval comes from the commanded feed rate (units/h). *)
VAR_INPUT
  BeltRunning : BOOL;
  BeltVel : REAL;
  BeltTravel : REAL;
  Spawned : DINT;
  Delivered : INT;
  SpeedCmd : REAL;
  IdleShutdownS : REAL;
  FeedRateUph : REAL;
  Demand : BOOL;
END_VAR
VAR_OUTPUT
  Belt1Run : BOOL;
  SpeedSP : REAL;
  SpawnerRun : BOOL;
  Phase : INT := 2;
END_VAR
VAR
  Ticks : DINT;
  FeedTicks : DINT;
  Interval : DINT;
  PulseT : DINT := 99;
END_VAR

SpeedSP := SpeedCmd;
IF PulseT < 3 THEN
  SpawnerRun := TRUE;
  PulseT := PulseT + 1;
ELSE
  SpawnerRun := FALSE;
END_IF;
IF FeedRateUph > 1.0 THEN
  Interval := REAL_TO_DINT(360000.0 / FeedRateUph);
ELSE
  Interval := 360000;
END_IF;
CASE Phase OF
  0:
    Belt1Run := FALSE;
    IF Demand THEN
      Phase := 3;
      Ticks := 0;
    END_IF;
  3:
    Belt1Run := TRUE;
    Ticks := Ticks + 1;
    IF Ticks >= 1000 THEN
      Phase := 2;
      FeedTicks := Interval;
    END_IF;
  2:
    Belt1Run := TRUE;
    FeedTicks := FeedTicks + 1;
    IF FeedTicks >= Interval THEN
      PulseT := 0;
      FeedTicks := 0;
    END_IF;
    IF NOT Demand THEN
      Phase := 1;
      Ticks := 0;
    END_IF;
  1:
    Belt1Run := TRUE;
    Ticks := Ticks + 1;
    IF Demand THEN
      Phase := 2;
      FeedTicks := Interval;
    ELSIF Ticks >= REAL_TO_DINT(IdleShutdownS * 100.0) THEN
      Phase := 0;
    END_IF;
END_CASE;
