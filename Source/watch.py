#!/usr/bin/env python3
"""Watch games of Candy Land play out on a colored board in the terminal.

Examples:
    python3 watch.py                      # one game, 4 players, 0.01 seconds per turn
    python3 watch.py --players 2 --delay 0.5   # slower: half a second per turn
    python3 watch.py --games 10           # 10 games in a row, with a running tally
    python3 watch.py --games 0            # keep playing games until you press q
    python3 watch.py --seed 12345         # replay the exact same game
    python3 watch.py --bright             # brighter colors

Each game has its own seed, shown on screen; `--seed` with that number replays it.
With --games and --seed S, the games use seeds S, S+1, S+2, ...

Keys while playing: space = pause/resume, + / - = faster/slower, q = quit.
"""

from __future__ import annotations

import argparse
import contextlib
import random
import select
import sys
import termios
import time
import tty

from display import CLEAR, HIDE_CURSOR, SHOW_CURSOR, BoardView, PLAYER_NAMES, player_text, use_palette
from engine import MAX_PLAYERS, MIN_PLAYERS, Board, Game, TurnResult, load_cards

TALLY_LINES = 2  # lines under the board for the running tally when playing several games


@contextlib.contextmanager
def keyboard():
    """Read single key presses without Enter (when stdin is a terminal)."""
    if not sys.stdin.isatty():
        yield lambda timeout: (time.sleep(timeout), None)[1]
        return
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    tty.setcbreak(fd)

    def read_key(timeout: float) -> str | None:
        ready, _, _ = select.select([sys.stdin], [], [], max(timeout, 0))
        return sys.stdin.read(1) if ready else None

    try:
        yield read_key
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)


class Controls:
    """Speed and pause state, shared by all the games in a run."""

    def __init__(self, read_key, delay: float):
        self.read_key = read_key
        self.delay = delay
        self.paused = False

    def wait(self, seconds: float | None, redraw) -> bool:
        """Wait `seconds` (None = the current turn delay) while handling keys.
        Calls redraw() whenever the status changes. Returns False if q was pressed."""
        start = time.monotonic()
        while True:
            length = self.delay if seconds is None else seconds
            remaining = None if self.paused else start + length - time.monotonic()
            if remaining is not None and remaining <= 0:
                return True
            key = self.read_key(0.1 if remaining is None else min(remaining, 0.1))
            if key == "q":
                return False
            if key == " ":
                self.paused = not self.paused
                start = time.monotonic()
            elif key in ("+", "="):
                self.delay = max(self.delay / 1.5, 0.01)
            elif key in ("-", "_"):
                self.delay = min(self.delay * 1.5, 10.0)
            else:
                continue
            redraw()

    def status(self, seed: int) -> str:
        keys = "PAUSED - space to resume" if self.paused else "space = pause   + / - = speed   q = quit"
        return f"seed {seed}   delay {self.delay:.2f}s   {keys}"


class Tally:
    """Results of the games finished so far."""

    def __init__(self, players: int, total: int):
        self.players = players
        self.total = total          # 0 = keep going until q
        self.wins = [0] * players
        self.turns: list[int] = []

    def add(self, game: Game) -> None:
        self.wins[game.winner] += 1
        self.turns.append(game.turn)

    def lines(self, playing: int) -> list[str]:
        of = f" of {self.total}" if self.total else ""
        done = len(self.turns)
        first = f"Game {playing}{of}   finished {done}"
        if done:
            first += (f"   average {sum(self.turns) / done:.1f} turns"
                      f"   shortest {min(self.turns)}   longest {max(self.turns)}")
        seats = "   ".join(
            player_text(p, f"P{p + 1}") + f" {w}" + (f" ({w / done:.0%})" if done else "")
            for p, w in enumerate(self.wins))
        return [first, f"Wins by seat:  {seats}"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--players", type=int, default=4, choices=range(MIN_PLAYERS, MAX_PLAYERS + 1))
    parser.add_argument("--delay", type=float, default=0.01, help="seconds between turns (default 0.01)")
    parser.add_argument("--games", type=int, default=1, help="games to play in a row; 0 = until q (default 1)")
    parser.add_argument("--between", type=float, default=1.0, help="seconds to show the result between games (default 1)")
    parser.add_argument("--seed", type=int, help="random seed; the same seed replays the same game")
    parser.add_argument("--bright", action="store_true", help="use bright colors instead of the muted ones")
    args = parser.parse_args()
    if args.games < 0:
        parser.error("--games must be 0 (no limit) or more")

    base_seed = args.seed if args.seed is not None else random.SystemRandom().randrange(2**32)
    board = Board.load()
    cards = load_cards()
    several = args.games != 1
    use_palette("bright" if args.bright else "muted")
    view = BoardView(board, extra_lines=TALLY_LINES if several else 0)
    tally = Tally(args.players, args.games)

    if warning := view.terminal_too_small():
        print(warning)
        time.sleep(2)

    sys.stdout.write(CLEAR + HIDE_CURSOR)
    try:
        with keyboard() as read_key:
            controls = Controls(read_key, max(args.delay, 0.0))
            number = 0
            while not args.games or number < args.games:
                number += 1
                seed = base_seed + number - 1
                game = Game(board, cards, args.players, random.Random(seed))
                last: TurnResult | None = None

                def draw(message: str | None = None) -> None:
                    extra = tally.lines(number) if several else []
                    sys.stdout.write(view.render(game, last, message or controls.status(seed), extra))
                    sys.stdout.flush()

                while game.winner is None:
                    draw()
                    if not controls.wait(None, draw):
                        draw(f"Stopped after {game.turn} turns.   seed {seed}")
                        return 0
                    last = game.play_turn()

                tally.add(game)
                result = f"{PLAYER_NAMES[game.winner]} wins after {game.turn} turns!   seed {seed}"
                more = not args.games or number < args.games
                if more:
                    result += f"   next game in {args.between:g}s"
                draw(result)
                if more and not controls.wait(max(args.between, 0.0), lambda: draw(
                        "PAUSED - space to resume" if controls.paused else result)):
                    return 0
            if several:
                draw(f"Finished {number} games.   seeds {base_seed}-{base_seed + number - 1}")
    finally:
        sys.stdout.write(SHOW_CURSOR + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
