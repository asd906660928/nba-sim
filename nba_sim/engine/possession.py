import math

import numpy as np
from numba import njit, prange

# Packed player columns, followed by five zone CDFs and five shot logits.
ACTIVE, WEIGHT, START, STAMINA, CLUTCH, USAGE, TOV, FT, FTR, ORB, DRB, AST, STL, BLK, PF = range(15)
# Box score column order is public and shared with the replay renderer.
MIN, PTS, FGM, FGA, TPM, TPA, FTM, FTA, OR, DR, AS, TO, ST, BL, FOUL, REG = range(16)
(
    PACE,
    EDGE,
    FORCE,
    PF_SCALE,
    FT_SCALE,
    TRANS,
    REBOUND,
    GARBAGE,
    TACTIC,
    DEPTH,
    TWO,
    THREE,
    FATIGUE,
    FAST,
    HEAVE,
    STEAL,
    BLOCK,
    ASSIST,
) = range(18)


@njit(cache=True)
def target_minutes(p, depth):
    m = len(p)
    active = np.zeros(m, np.bool_)
    for trial in range(100):
        n = 0
        for j in range(m):
            active[j] = np.random.random() < p[j, ACTIVE]
            n += active[j]
        if n >= 5:
            break
    if n < 5:
        raise ValueError("No valid lineup")
    w = np.zeros(m)
    rank = 0
    for j in range(m):
        if active[j]:
            rank += 1
            w[j] = max(1.0, p[j, WEIGHT]) if rank <= max(5, round(depth)) or p[j, START] >= 1 else 0.0
    minutes = np.zeros(m)
    for _ in range(m):
        room = 240.0 - minutes.sum()
        if room < 1.0e-7:
            break
        total = w.sum()
        for j in range(m):
            minutes[j] += room * w[j] / total
            if minutes[j] >= 48.0:
                w[j] = 0.0
                minutes[j] = 48.0
    return minutes, active


@njit(cache=True)
def lineup(p, box, minutes, active, prev, elapsed, margin, garbage):
    m = len(minutes)
    five = np.empty(5, np.int64)
    scores = np.full(m, -1.0e8)
    for j in range(m):
        if not active[j]:
            continue
        # Track the cumulative target at the next change, keeping late deficits feasible.
        demand = minutes[j] * min(1.0, (elapsed + 2.0) / 48.0) - box[j, REG]
        if elapsed < 48 and minutes[j] - box[j, REG] >= 48 - elapsed:
            demand += 48.0
        if elapsed >= 48:
            demand = minutes[j] / 6
        if elapsed == 0:
            demand += p[j, START] * 4.0
        if elapsed >= 43 and abs(margin) <= 5:
            demand += p[j, CLUTCH] * 2
        if elapsed >= 43 and abs(margin) >= garbage:
            demand -= minutes[j] / 4
        if box[j, FOUL] >= 6:
            demand -= 1000
        elif box[j, FOUL] >= 2 + int(elapsed / 12) and elapsed < 42:
            demand -= 3.0
        for k in range(5):
            if prev[k] == j:
                demand += 0.7 * p[j, STAMINA]
        if minutes[j] == 0 and (elapsed < 43 or abs(margin) < garbage):
            demand -= 50
        scores[j] = demand
    for k in range(5):
        j = np.argmax(scores)
        five[k] = j
        scores[j] = -1.0e9
    return five


@njit(inline="always")
def player(p, five, field, u, other=-1):
    total = 0.0
    for j in five:
        if j != other:
            total += max(0.0001, p[j, field])
    v = total * u
    for j in five:
        if j != other:
            v -= max(0.0001, p[j, field])
            if v <= 0:
                return j
    return five[0]


@njit(inline="always")
def logit_p(x):
    return 1.0 / (1.0 + math.exp(-x))


@njit(cache=True)
def game(seed, players, teams, noise, adjust, stats, periods, log):
    np.random.seed(seed)
    m = players.shape[1]
    mins = np.zeros((2, m))
    active = np.zeros((2, m), np.bool_)
    five = np.full((2, 5), -1, np.int64)
    for s in range(2):
        mins[s], active[s] = target_minutes(players[s], teams[s, DEPTH])
    # Match adjacent paths with opposite opening possessions. Injury draws above
    # remain independent. This reduces Monte Carlo error without changing a game's law.
    np.random.seed((seed // 2 + 2147483647) % 4294967295)
    pace = teams[0, PACE] * math.exp(adjust[2]) + noise[0] * np.random.randn()
    shared = noise[1] * np.random.randn()
    efficiency = np.empty(2)
    for s in range(2):
        efficiency[s] = teams[s, EDGE] + shared + noise[2] * np.random.randn() + adjust[s]
    score = np.zeros(2, np.int64)
    team_fouls = np.zeros(2, np.int64)
    totals = np.zeros((2, 3))
    nlog = 0
    first = (int(np.random.random() * 2) + seed % 2) % 2
    lineup_edge = np.zeros(2)
    elapsed = 0.0
    period = 0
    # A fixed draw for each trip keeps anchor iterations coupled.
    u = np.empty(20)
    paired = np.full(2, -1.0)
    for q in range(8):
        if q >= 4 and score[0] != score[1]:
            break
        period = q + 1
        duration = 12.0 if q < 4 else 5.0
        trips = max(8, int(round(2 * pace * duration / 48 + np.random.randn() * 1.3)))
        team_fouls[:] = 0
        step = duration / trips
        prev_block = -1
        for trip in range(trips):
            s = (first + trip + int(q == 1 or q == 2)) % 2
            d = 1 - s
            t = teams[s]
            p = players[s]
            opp = players[d]
            box = stats[s]
            db = stats[d]
            lead = score[s] - score[d]
            block = int(trip * step / 2)
            foul_out = False
            for team_idx in range(2):
                for slot in range(5):
                    idx = five[team_idx, slot]
                    if idx >= 0 and stats[team_idx, idx, FOUL] >= 6:
                        foul_out = True
            if block != prev_block or foul_out:
                for side in range(2):
                    five[side] = lineup(
                        players[side],
                        stats[side],
                        mins[side],
                        active[side],
                        five[side],
                        elapsed,
                        lead,
                        teams[side, GARBAGE],
                    )
                for side in range(2):
                    impact = 0.0
                    for slot in range(5):
                        impact += (
                            players[side, five[side, slot], 25]
                            - players[1 - side, five[1 - side, slot], 26]
                        )
                    lineup_edge[side] = 2.0 * impact
                prev_block = block
            for side in range(2):
                for j in five[side]:
                    stats[side, j, MIN] += step
                    if q < 4:
                        stats[side, j, REG] += step
            elapsed += step
            remaining = (trips - trip - 1) * step * 60
            totals[s, 0] += 1
            stop_clock = q >= 3 and 1 <= lead <= 8 and remaining <= teams[d, TACTIC] and trip < trips - 1
            for r in range(20):
                u[r] = np.random.random()
            # Independent second chances use a local stream and do not shift later trips.
            state = int(u[19] * 4294967296.0)
            for chance in range(20):
                if chance:
                    for r in range(19):
                        state = (1664525 * state + 1013904223) & 4294967295
                        u[r] = state / 4294967296.0
                shooter = player(p, five[s], USAGE, u[0])
                defender = player(opp, five[d], PF, u[1])
                b = box[shooter]
                a = p[shooter]
                fast = chance == 0 and u[2] < t[TRANS]
                event = 0
                zone = -1
                ft = 0
                made = 0
                ast = -1
                rebound = -1
                action = -1
                points = 0
                another = False
                if chance == 0 and not stop_clock and u[3] < a[TOV] * t[FORCE]:
                    b[TO] += 1
                    event = 1
                    if u[4] < t[STEAL]:
                        action = player(opp, five[d], STL, u[5])
                        db[action, ST] += 1
                        event = 2
                elif chance == 0 and (stop_clock or u[6] < t[PF_SCALE]):
                    db[defender, FOUL] += 1
                    team_fouls[d] += 1
                    event = 3
                    if team_fouls[d] >= (5 if q < 4 else 4):
                        ft = 2
                    else:
                        another = True
                else:
                    zone = 0
                    while zone < 4 and u[7] > a[15 + zone]:
                        zone += 1
                    three = zone >= 3
                    value = 3 if three else 2
                    fatigue = max(0.0, b[MIN] / max(1.0, a[STAMINA] * 36) - 0.7)
                    delta = (
                        efficiency[s]
                        + lineup_edge[s]
                        + (t[THREE] if three else t[TWO])
                        + fatigue * t[FATIGUE]
                    )
                    if fast:
                        delta += t[FAST]
                    if trip == trips - 1:
                        delta += t[HEAVE]
                    foul = u[8] < t[FT_SCALE] * a[FTR] / value
                    draw = u[9]
                    if paired[s] >= 0.0:
                        if u[5] < noise[3]:
                            draw = 1.0 - paired[s]
                        paired[s] = -1.0
                    else:
                        paired[s] = draw
                    hit = draw < logit_p(a[20 + zone] + delta)
                    if foul:
                        db[defender, FOUL] += 1
                        team_fouls[d] += 1
                        ft = 1 if hit and u[10] < 0.25 else value
                        hit = ft == 1
                    if not foul or hit:
                        b[FGA] += 1
                        b[TPA] += int(three)
                    if hit:
                        event = 4
                        points = value
                        b[FGM] += 1
                        b[TPM] += int(three)
                        if u[11] < t[ASSIST]:
                            ast = player(p, five[s], AST, u[12], shooter)
                            box[ast, AS] += 1
                    elif foul:
                        event = 5
                    elif u[13] < t[BLOCK]:
                        action = player(opp, five[d], BLK, u[14])
                        db[action, BL] += 1
                        event = 6
                    else:
                        event = 7
                    if fast:
                        totals[s, 1] += 1
                    if chance:
                        totals[s, 2] += 1
                missed = event in (6, 7)
                if ft:
                    for k in range(ft):
                        missed = u[15 + k] >= a[FT]
                        made += int(not missed)
                    b[FTA] += ft
                    b[FTM] += made
                    points += made
                if missed:
                    another = u[18] < t[REBOUND]
                    if another:
                        rebound = player(p, five[s], ORB, u[10])
                        box[rebound, OR] += 1
                    else:
                        rebound = player(opp, five[d], DRB, u[10])
                        db[rebound, DR] += 1
                b[PTS] += points
                score[s] += points
                periods[q, s] += points
                if nlog < len(log):
                    log[nlog, 0] = period
                    log[nlog, 1] = int(round(remaining))
                    log[nlog, 2] = s
                    log[nlog, 3] = shooter
                    log[nlog, 4] = event
                    log[nlog, 5] = zone
                    log[nlog, 6] = ft
                    log[nlog, 7] = made
                    log[nlog, 8] = ast
                    log[nlog, 9] = rebound
                    log[nlog, 10] = int(another)
                    log[nlog, 11] = action
                    log[nlog, 12] = score[0]
                    log[nlog, 13] = score[1]
                    log[nlog, 14] = defender
                    log[nlog, 15] = int(fast)
                    log[nlog, 16] = int(stop_clock)
                    nlog += 1
                if not another:
                    break
    return score[0], score[1], period, totals[0, 0], totals[1, 0], nlog


@njit(cache=True, parallel=True)
def batch(seed, n, players, teams, noise, adjust):
    stats = np.zeros((n, 2, players.shape[1], 16))
    periods = np.zeros((n, 8, 2))
    games = np.empty((n, 5))
    for i in prange(n):
        log = np.empty((0, 17), np.int64)
        a, b, q, x, y, _ = game(
            (seed + i) % 4294967295, players, teams, noise, adjust, stats[i], periods[i], log
        )
        games[i, 0] = a
        games[i, 1] = b
        games[i, 2] = q
        games[i, 3] = x
        games[i, 4] = y
    return games, stats, periods
