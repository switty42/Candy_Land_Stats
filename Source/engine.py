"""Candy Land game engine: board, deck and the standard rules.

Rules (2010 "Kingdom of Sweet Adventures" rulebook, standard game only):
  * One-block card: move forward to the next space of that color.
  * Two-block card: move forward to the second space of that color.
  * The rainbow space at the end matches every color, so a color card with no
    matching space left ahead takes the pawn to the rainbow (the finish).
  * Picture card: move forward or backward to the matching pink picture space.
  * Shortcuts: a color move that ends exactly on a shortcut entry space takes
    the shortcut. The simulator always takes it (the rulebook says "can").
  * Licorice: a move that ends exactly on a licorice space makes the player
    lose their next turn.
  * Pawns may share spaces. First pawn to reach the rainbow space wins.

Choices the rulebook leaves open (decided by the user):
  * The deck is shuffled at the start of each game.
  * When the draw pile runs out, the discard pile is shuffled into a new one.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent  # board.json and cards.json sit beside this file
MIN_PLAYERS = 2
MAX_PLAYERS = 4


@dataclass(frozen=True)
class Card:
    kind: str                  # "color" or "picture"
    color: str | None = None   # for color cards
    blocks: int = 0            # 1 or 2, for color cards
    picture: str | None = None  # for picture cards

    def label(self) -> str:
        if self.kind == "picture":
            return f"{self.picture.replace('_', ' ')} picture card"
        return f"{'double' if self.blocks == 2 else 'single'} {self.color}"


class Board:
    def __init__(self, data: dict):
        self.spaces: list[dict] = data["spaces"]
        self.colors: list[str] = data["colors"]
        self.start: int = data["start"]
        self.finish: int = data["finish"]
        self.shortcuts: dict[int, int] = {s["from"]: s["to"] for s in data["shortcuts"]}
        self.shortcut_names: dict[int, str] = {s["from"]: s["name"] for s in data["shortcuts"]}
        self.picture_space: dict[str, int] = {
            s["picture"]: s["index"] for s in self.spaces if s["type"] == "picture"
        }
        self.licorice: set[int] = {s["index"] for s in self.spaces if s.get("licorice")}
        self._validate()

    @classmethod
    def load(cls, path: Path = DATA_DIR / "board.json") -> Board:
        return cls(json.loads(path.read_text()))

    def _validate(self) -> None:
        if [s["index"] for s in self.spaces] != list(range(len(self.spaces))):
            raise ValueError("board spaces must be numbered 0..N in order")
        if self.spaces[self.finish]["type"] != "rainbow":
            raise ValueError("finish must be the rainbow space")
        for src, dst in self.shortcuts.items():
            if self.spaces[src].get("shortcut_to") != dst or self.spaces[dst].get("shortcut_from") != src:
                raise ValueError(f"shortcut {src}->{dst} does not match the space tags")

    def color_target(self, pos: int, color: str, blocks: int) -> int:
        """Space reached from `pos` by a color card. The rainbow matches every color."""
        found = 0
        for i in range(pos + 1, self.finish + 1):
            space = self.spaces[i]
            if space["type"] == "rainbow" or space.get("color") == color:
                found += 1
                if found == blocks or i == self.finish:
                    return i
        return self.finish


def load_cards(path: Path = DATA_DIR / "cards.json") -> list[Card]:
    data = json.loads(path.read_text())
    cards: list[Card] = []
    for entry in data["cards"]:
        if entry["type"] == "color":
            card = Card("color", color=entry["color"], blocks=entry["blocks"])
        else:
            card = Card("picture", picture=entry["picture"])
        cards.extend([card] * entry["count"])
    if len(cards) != data["total_cards"]:
        raise ValueError(f"cards.json lists {len(cards)} cards, expected {data['total_cards']}")
    return cards


class Deck:
    """Draw pile plus discard pile; reshuffles the discards when the draw pile is empty."""

    def __init__(self, cards: list[Card], rng: random.Random):
        self.rng = rng
        self.draw_pile = list(cards)
        self.rng.shuffle(self.draw_pile)
        self.discards: list[Card] = []
        self.reshuffles = 0

    def draw(self) -> Card:
        if not self.draw_pile:
            self.draw_pile, self.discards = self.discards, []
            self.rng.shuffle(self.draw_pile)
            self.reshuffles += 1
        return self.draw_pile.pop()

    def discard(self, card: Card) -> None:
        self.discards.append(card)


@dataclass
class PlayerStats:
    turns: int = 0             # turns taken, including turns lost to licorice
    cards_drawn: int = 0
    turns_lost: int = 0
    shortcuts: int = 0
    licorice: int = 0
    picture_cards: int = 0     # picture cards drawn
    sent_back: int = 0         # picture cards that moved the pawn backward


@dataclass
class TurnResult:
    turn: int                  # 1-based turn number for the whole game
    player: int                # 0-based player index
    card: Card | None          # None when the turn was lost to licorice
    start: int
    end: int
    events: list[str] = field(default_factory=list)
    winner: int | None = None


class Game:
    def __init__(self, board: Board, cards: list[Card], num_players: int, rng: random.Random):
        if not MIN_PLAYERS <= num_players <= MAX_PLAYERS:
            raise ValueError(f"Candy Land is for {MIN_PLAYERS} to {MAX_PLAYERS} players")
        self.board = board
        self.deck = Deck(cards, rng)
        self.num_players = num_players
        self.positions = [board.start] * num_players
        self.lose_next_turn = [False] * num_players
        self.stats = [PlayerStats() for _ in range(num_players)]
        self.current = 0       # player 0 goes first
        self.turn = 0
        self.winner: int | None = None
        self.shortcut_uses = {src: 0 for src in board.shortcuts}  # by entry space

    def play_turn(self) -> TurnResult:
        if self.winner is not None:
            raise RuntimeError("game is already over")
        self.turn += 1
        p = self.current
        stats = self.stats[p]
        stats.turns += 1
        start = self.positions[p]
        result = TurnResult(self.turn, p, None, start, start)

        if self.lose_next_turn[p]:
            self.lose_next_turn[p] = False
            stats.turns_lost += 1
            result.events.append("stuck on licorice, loses this turn")
        else:
            card = self.deck.draw()
            stats.cards_drawn += 1
            result.card = card
            if card.kind == "picture":
                stats.picture_cards += 1
                pos = self.board.picture_space[card.picture]
                if pos < start:
                    stats.sent_back += 1
                    result.events.append(f"sent back {start - pos} spaces")
            else:
                pos = self.board.color_target(start, card.color, card.blocks)
                if pos in self.board.shortcuts:
                    dst = self.board.shortcuts[pos]
                    stats.shortcuts += 1
                    self.shortcut_uses[pos] += 1
                    result.events.append(f"takes the shortcut from {pos} to {dst}")
                    pos = dst
            if pos in self.board.licorice:
                self.lose_next_turn[p] = True
                stats.licorice += 1
                result.events.append("lands on licorice, will lose next turn")
            self.positions[p] = pos
            self.deck.discard(card)
            result.end = pos
            if pos == self.board.finish:
                self.winner = p
                result.winner = p
                result.events.append("reaches the rainbow space and wins!")

        self.current = (p + 1) % self.num_players
        return result

    def play(self, max_turns: int = 100_000) -> int:
        """Play to the end and return the winner's index."""
        while self.winner is None:
            if self.turn >= max_turns:
                raise RuntimeError(f"game did not finish within {max_turns} turns")
            self.play_turn()
        return self.winner
