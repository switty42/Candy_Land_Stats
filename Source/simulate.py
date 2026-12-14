#!/usr/bin/env python3
"""Play many Candy Land games without the display and report statistics.

Examples:
    python3 simulate.py                          # 100,000 games each for 2, 3 and 4 players
    python3 simulate.py --games 1000000          # a million games per player count
    python3 simulate.py --players 4 --seed 7     # only 4 players, reproducible
    python3 simulate.py --json results.json      # also save the numbers to a file

The same --seed always gives the same results. The report lists the seeds of the
shortest and longest games; watch one with: python3 watch.py --players N --seed SEED
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

from engine import MAX_PLAYERS, MIN_PLAYERS, Board, load_cards
from stats import CHUNK, Summary, mean, percentile, run_chunk, stdev, win_rate_interval

_BOARD = None
_CARDS = None


def _chunk_worker(players: int, base_seed: int, chunk: int, games: int) -> Summary:
    global _BOARD, _CARDS
    if _BOARD is None:
        _BOARD, _CARDS = Board.load(), load_cards()
    return run_chunk(_BOARD, _CARDS, players, base_seed, chunk, games)


def simulate(players: int, games: int, seed: int, jobs: int) -> Summary:
    sizes = [CHUNK] * (games // CHUNK) + ([games % CHUNK] if games % CHUNK else [])
    total = Summary(players)
    done = 0
    start = time.monotonic()

    def progress() -> None:
        rate = done / max(time.monotonic() - start, 1e-9)
        sys.stderr.write(f"\r  {players} players: {done:,}/{games:,} games ({rate:,.0f} games/s)   ")
        sys.stderr.flush()

    if jobs == 1:
        for chunk, size in enumerate(sizes):
            total.merge(_chunk_worker(players, seed, chunk, size))
            done += size
            progress()
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            futures = [pool.submit(_chunk_worker, players, seed, chunk, size) for chunk, size in enumerate(sizes)]
            for future in as_completed(futures):
                total.merge(future.result())
                done = total.games
                progress()
    sys.stderr.write("\n")
    return total


def ordinal(n: int) -> str:
    return {1: "1st", 2: "2nd", 3: "3rd"}.get(n, f"{n}th")


def histogram(hist, width: int = 50, bucket: int = 10, cap: int = 150) -> list[str]:
    buckets: dict[int, int] = {}
    for turns, count in hist.items():
        key = min(turns // bucket * bucket, cap)
        buckets[key] = buckets.get(key, 0) + count
    biggest = max(buckets.values())
    total = sum(buckets.values())
    lines = []
    for key in range(0, cap + 1, bucket):
        count = buckets.get(key, 0)
        label = f"{key}+" if key == cap else f"{key}-{key + bucket - 1}"
        bar = "#" * round(width * count / biggest)
        share = count / total
        share_text = "<0.01%" if 0 < share < 0.00005 else f"{share:.2%}"  # rare but not zero
        lines.append(f"    {label:>8} turns  {share_text:>6}  {count:>9,} games  {bar}")
    return lines


def report(s: Summary, board: Board) -> str:
    n, g = s.players, s.games
    fair = 1 / n
    out = [f"=== {n} players: {g:,} games ===", "", "Who wins, by turn order"]
    out.append(f"    {'Seat':<6}{'Wins':>12}{'Win rate':>11}{'95% range':>12}   vs. fair share ({fair:.1%})")
    for seat in range(n):
        p, half = win_rate_interval(s.wins[seat], g)
        diff = (p - fair) * 100
        rel = (p / fair - 1) * 100
        out.append(f"    {ordinal(seat + 1):<6}{s.wins[seat]:>12,}{p:>11.2%}{'±' + format(half, '.2%'):>12}"
                   f"   {diff:+.2f} points ({rel:+.1f}%)")
    out += ["", "Game length (turns = all players' turns added up, including turns lost to licorice)"]
    out.append(f"    average {mean(s.turns):.1f}   median {percentile(s.turns, 0.5)}"
               f"   middle 80% of games: {percentile(s.turns, 0.1)}-{percentile(s.turns, 0.9)}"
               f"   std dev {stdev(s.turns):.1f}")
    out.append(f"    shortest {s.shortest[0]} turns (seed {s.shortest[1]})"
               f"   longest {s.longest[0]} turns (seed {s.longest[1]})")
    out.append(f"    winner's own turns: average {mean(s.rounds):.1f}   median {percentile(s.rounds, 0.5)}")
    out += ["", "Per game, on average (all players together)"]
    out.append(f"    cards drawn {s.cards_drawn / g:.1f}   picture cards {s.picture_cards / g:.2f}"
               f"   sent back by a picture card {s.sent_back / g:.2f}   licorice stops {s.licorice / g:.2f}")
    shortcut_text = "   ".join(f"{board.shortcut_names[src]} {s.shortcut_uses[src] / g:.2f}" for src in board.shortcuts)
    out.append(f"    shortcuts taken: {shortcut_text}")
    out.append(f"    winner took at least one shortcut in {s.winner_used_shortcut / g:.1%} of games")
    out.append(f"    deck reshuffled in {s.games_with_reshuffle / g:.1%} of games"
               f"   reshuffles per game {s.reshuffles / g:.3f}")
    out += ["", "How long games last"] + histogram(s.turns)
    return "\n".join(out)


def to_json(s: Summary) -> dict:
    return {
        "players": s.players, "games": s.games,
        "wins_by_seat": s.wins,
        "win_rate_by_seat": [w / s.games for w in s.wins],
        "turns": {"mean": mean(s.turns), "median": percentile(s.turns, 0.5), "stdev": stdev(s.turns),
                  "p10": percentile(s.turns, 0.1), "p90": percentile(s.turns, 0.9),
                  "shortest": {"turns": s.shortest[0], "seed": s.shortest[1]},
                  "longest": {"turns": s.longest[0], "seed": s.longest[1]},
                  "histogram": {str(k): v for k, v in sorted(s.turns.items())}},
        "winner_turns": {"mean": mean(s.rounds), "median": percentile(s.rounds, 0.5)},
        "per_game": {"cards_drawn": s.cards_drawn / s.games, "picture_cards": s.picture_cards / s.games,
                     "sent_back": s.sent_back / s.games,
                     "licorice": s.licorice / s.games, "lost_turns": s.lost_turns / s.games,
                     "shortcuts": {str(k): v / s.games for k, v in s.shortcut_uses.items()}},
        "winner_used_shortcut_rate": s.winner_used_shortcut / s.games,
        "reshuffle_rate": s.games_with_reshuffle / s.games,
        "reshuffles_per_game": s.reshuffles / s.games,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--games", type=int, default=100_000, help="games per player count (default 100,000)")
    parser.add_argument("--players", type=int, nargs="+", default=[2, 3, 4],
                        choices=range(MIN_PLAYERS, MAX_PLAYERS + 1), help="player counts to run (default 2 3 4)")
    parser.add_argument("--seed", type=int, help="random seed; the same seed gives the same results")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="CPU cores to use (default: all)")
    parser.add_argument("--json", metavar="FILE", help="also save the results as JSON")
    args = parser.parse_args()
    if args.games < 1:
        parser.error("--games must be at least 1")

    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(2**32)
    board = Board.load()
    started = time.monotonic()
    print(f"Candy Land simulation: {args.games:,} games per player count, seed {seed}, {args.jobs} CPU core(s)")
    results = [simulate(players, args.games, seed, max(1, args.jobs)) for players in args.players]
    elapsed = time.monotonic() - started

    for s in results:
        print()
        print(report(s, board))
    if len(results) > 1:
        print("\n=== Summary ===")
        print(f"    {'Players':<9}{'1st player wins':>17}{'fair share':>12}{'avg turns':>11}{'median':>8}")
        for s in results:
            print(f"    {s.players:<9}{s.wins[0] / s.games:>17.2%}{1 / s.players:>12.1%}"
                  f"{mean(s.turns):>11.1f}{percentile(s.turns, 0.5):>8}")
    print(f"\nDone in {elapsed:.1f} s. Seed {seed}.")

    if args.json:
        with open(args.json, "w") as f:
            json.dump({"seed": seed, "games_per_player_count": args.games,
                       "results": [to_json(s) for s in results]}, f, indent=2)
        print(f"Saved {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
