"""Run many Candy Land games (no display) and collect statistics.

Games are played in fixed-size chunks. Each chunk gets its own random generator
derived from the run's seed, and each game inside a chunk gets its own seed from
that generator. So:
  * the same --seed always gives the same results, however many CPU cores run it;
  * any single game (e.g. the longest one) can be replayed with
    `python3 watch.py --players N --seed <game seed>`.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from dataclasses import dataclass, field

from engine import Board, Card, Game

CHUNK = 5_000  # games per chunk


@dataclass
class Summary:
    """Running totals for many games with the same number of players."""
    players: int
    games: int = 0
    wins: list[int] = field(default_factory=list)        # wins by seat (0 = went first)
    turns: Counter = field(default_factory=Counter)      # total turns in the game -> count
    rounds: Counter = field(default_factory=Counter)     # winner's own turns -> count
    cards_drawn: int = 0
    lost_turns: int = 0
    licorice: int = 0
    picture_cards: int = 0
    sent_back: int = 0
    reshuffles: int = 0
    games_with_reshuffle: int = 0
    shortcut_uses: Counter = field(default_factory=Counter)   # entry space -> times taken
    winner_used_shortcut: int = 0                              # games whose winner took a shortcut
    shortest: tuple[int, int] | None = None   # (turns, game seed)
    longest: tuple[int, int] | None = None

    def __post_init__(self):
        if not self.wins:
            self.wins = [0] * self.players

    def add(self, game: Game, seed: int) -> None:
        self.games += 1
        self.wins[game.winner] += 1
        self.turns[game.turn] += 1
        self.rounds[game.stats[game.winner].turns] += 1
        self.reshuffles += game.deck.reshuffles
        self.games_with_reshuffle += game.deck.reshuffles > 0
        for s in game.stats:
            self.cards_drawn += s.cards_drawn
            self.lost_turns += s.turns_lost
            self.licorice += s.licorice
            self.picture_cards += s.picture_cards
            self.sent_back += s.sent_back
        for src, uses in game.shortcut_uses.items():
            self.shortcut_uses[src] += uses
        if game.stats[game.winner].shortcuts:
            self.winner_used_shortcut += 1
        self._note_extremes((game.turn, seed))

    def merge(self, other: Summary) -> None:
        self.games += other.games
        self.wins = [a + b for a, b in zip(self.wins, other.wins)]
        self.turns.update(other.turns)
        self.rounds.update(other.rounds)
        for name in ("cards_drawn", "lost_turns", "licorice", "picture_cards", "sent_back", "reshuffles",
                     "games_with_reshuffle", "winner_used_shortcut"):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        self.shortcut_uses.update(other.shortcut_uses)
        for game in (other.shortest, other.longest):
            if game:
                self._note_extremes(game)

    def _note_extremes(self, game: tuple[int, int]) -> None:
        """Track the shortest and longest game; ties go to the smaller seed so results never
        depend on the order chunks finish in."""
        turns, seed = game
        if self.shortest is None or (turns, seed) < self.shortest:
            self.shortest = game
        if self.longest is None or (-turns, seed) < (-self.longest[0], self.longest[1]):
            self.longest = game


def run_chunk(board: Board, cards: list[Card], players: int, base_seed: int, chunk: int, games: int) -> Summary:
    """Play `games` games; the result depends only on (base_seed, players, chunk)."""
    chunk_rng = random.Random(f"candyland-{base_seed}-{players}-{chunk}")
    summary = Summary(players)
    for _ in range(games):
        seed = chunk_rng.getrandbits(48)
        game = Game(board, cards, players, random.Random(seed))
        game.play()
        summary.add(game, seed)
    return summary


# ---- helpers for reporting -------------------------------------------------

def mean(hist: Counter) -> float:
    n = sum(hist.values())
    return sum(k * v for k, v in hist.items()) / n


def stdev(hist: Counter) -> float:
    n = sum(hist.values())
    m = mean(hist)
    return math.sqrt(sum(v * (k - m) ** 2 for k, v in hist.items()) / n)


def percentile(hist: Counter, q: float) -> int:
    """Smallest value with at least fraction q of games at or below it."""
    n = sum(hist.values())
    target = q * n
    running = 0
    for k in sorted(hist):
        running += hist[k]
        if running >= target:
            return k
    return max(hist)


def win_rate_interval(wins: int, games: int) -> tuple[float, float]:
    """Win rate and the half-width of its 95% confidence interval."""
    p = wins / games
    return p, 1.96 * math.sqrt(p * (1 - p) / games)
