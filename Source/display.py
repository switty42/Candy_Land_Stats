"""Terminal display of the Candy Land board as rows of spaces (ANSI colors, standard library only).

The track reads left to right like text and wraps onto several rows. The size of
each space is chosen to fill the terminal: wider and taller spaces when there is
room, fewer spaces per row and more rows. A row looks like:

       12       13       14       15         <- space numbers
    ███████  ███████  ███████  ███████       <- the colored space (2 lines tall
    ███████  ███████  ██CUP██  ███████          when there is room; labels inside)
       1                 2 4                 <- pawns on each space
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass

from engine import Board, Game, TurnResult

GAP = 2          # blank columns between spaces
MARGIN = 2       # left margin
STATUS_LINES = 9  # lines used below the board
MIN_CELL = 4      # narrowest space that still fits labels like "STAR" and 4 pawns

# 256-color background codes for each kind of space, and which ones need dark text.
PALETTES = {
    "muted": {
        "bg": {"red": 124, "purple": 97, "yellow": 186, "blue": 67,
               "orange": 172, "green": 71, "pink": 182, "start": 248},
        "dark_text": {"yellow", "orange", "green", "pink", "start"},
        "players": [255, 116, 218, 229],  # soft white, teal, pink, cream
    },
    "bright": {
        "bg": {"red": 196, "purple": 129, "yellow": 220, "blue": 33,
               "orange": 208, "green": 34, "pink": 218, "start": 250},
        "dark_text": {"yellow", "orange", "pink", "start"},
        "players": [231, 51, 213, 226],   # white, cyan, pink, yellow
    },
}
BG = dict(PALETTES["muted"]["bg"])
DARK_TEXT = set(PALETTES["muted"]["dark_text"])
RAINBOW = ["red", "orange", "yellow", "green", "blue", "purple"]
PICTURE_LABEL = {
    "cupcake": "CUPCAKE", "ice_cream": "ICE CREAM", "gummy_star": "STAR", "gingerbread": "GINGER",
    "lollipop": "LOLLIPOP", "popsicle": "POPSICLE", "chocolate": "CHOCOLATE",
}
PICTURE_SHORT = {
    "cupcake": "CUP", "ice_cream": "ICE", "gummy_star": "STAR", "gingerbread": "GING",
    "lollipop": "LOLY", "popsicle": "POP", "chocolate": "CHOC",
}
PLAYER_NAMES = ["Player 1", "Player 2", "Player 3", "Player 4"]
PLAYER_FG = list(PALETTES["muted"]["players"])


def use_palette(name: str) -> None:
    """Switch the colors used for drawing ("muted" or "bright")."""
    palette = PALETTES[name]
    BG.clear(); BG.update(palette["bg"])
    DARK_TEXT.clear(); DARK_TEXT.update(palette["dark_text"])
    PLAYER_FG[:] = palette["players"]

RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[38;5;244m"
HOME = "\x1b[H"
CLEAR = "\x1b[2J"
CLEAR_TO_END = "\x1b[J"
EOL = "\x1b[K"
HIDE_CURSOR = "\x1b[?25l"
SHOW_CURSOR = "\x1b[?25h"


def paint(text: str, bg: int, dark_text: bool) -> str:
    fg = 16 if dark_text else 231
    return f"\x1b[48;5;{bg}m\x1b[38;5;{fg}m{BOLD}{text}{RESET}"


def player_text(p: int, text: str) -> str:
    return f"\x1b[38;5;{PLAYER_FG[p]}m{BOLD}{text}{RESET}"


@dataclass(frozen=True)
class Layout:
    per_row: int      # spaces per row
    width: int        # characters per space
    height: int       # lines of color per space (1 to 3)
    spacer: bool      # blank line between rows
    rows: int

    @property
    def lines(self) -> int:
        return self.rows * (1 + self.height + self.spacer)


class BoardView:
    def __init__(self, board: Board, extra_lines: int = 0):
        self.board = board
        self.count = len(board.spaces)
        self.reserved = STATUS_LINES + extra_lines  # lines kept free below the board

    def layout(self) -> Layout:
        """Pick the biggest spaces that fit the terminal."""
        size = shutil.get_terminal_size((80, 24))
        usable = size.lines - self.reserved
        best = None
        for per_row in range(8, self.count + 1):
            width = (size.columns - MARGIN) // per_row - GAP
            if width < MIN_CELL:
                break
            rows = -(-self.count // per_row)
            for height in (3, 2, 1):
                for spacer in (True, False):
                    lay = Layout(per_row, min(width, 12), height, spacer, rows)
                    if lay.lines > usable:
                        continue
                    # bigger area per space first, then more rows, then a spacer line
                    score = (lay.width * lay.height, rows, spacer)
                    if best is None or score > best[0]:
                        best = (score, lay)
        if best is None:  # terminal too small to fit everything: smallest readable layout
            per_row = max(8, (size.columns - MARGIN) // (MIN_CELL + GAP))
            return Layout(per_row, MIN_CELL, 1, False, -(-self.count // per_row))
        return best[1]

    def _label(self, index: int, width: int) -> str:
        space = self.board.spaces[index]
        if space["type"] == "picture":
            full = PICTURE_LABEL[space["picture"]]
            return full if len(full) <= width else PICTURE_SHORT[space["picture"]]
        if space["type"] == "start":
            return "START" if width >= 5 else "GO"
        if space["type"] == "rainbow":
            return "FINISH" if width >= 6 else "END"
        if space.get("licorice"):
            return "LICORICE" if width >= 8 else "LIC"
        if index in self.board.shortcuts:
            dest = self.board.shortcuts[index]
            return f"GO>{dest}" if width >= 5 else f">{dest}"
        return ""

    def _cell_line(self, index: int, width: int, label: str, players: list[int]) -> str:
        """One line of a space's colored block, with an optional label and pawn chips."""
        n = len(players)
        if 3 * n + (n - 1) <= width:
            chip_pad, sep = " ", " "      # " 1 " " 2 "  roomy chips with gaps
        elif 3 * n <= width:
            chip_pad, sep = " ", ""       # " 1 "" 2 "   roomy chips, no gaps
        else:
            chip_pad, sep = "", " " if 2 * n - 1 <= width else ""
        chips: list[tuple[str, int | None]] = []
        for k, p in enumerate(players):
            if k and sep:
                chips.append((sep, None))
            chips.extend((ch, p) for ch in f"{chip_pad}{p + 1}{chip_pad}")
        if label and players and len(label) + 1 + len(chips) > width:
            label = ""  # not enough room for both: the pawns win
        content = [(ch, None) for ch in label] + ([(" ", None)] if label and chips else []) + chips
        left = (width - len(content)) // 2
        content = [(" ", None)] * left + content + [(" ", None)] * (width - len(content) - left)

        space = self.board.spaces[index]
        key = {"picture": "pink", "start": "start"}.get(space["type"], space.get("color", "start"))
        out = []
        for k, (ch, player) in enumerate(content):
            if player is not None:
                out.append(f"\x1b[48;5;16m\x1b[38;5;{PLAYER_FG[player]}m{BOLD}{ch}{RESET}")
            elif space["type"] == "rainbow":
                stripe = RAINBOW[k % len(RAINBOW)]
                out.append(paint(ch, BG[stripe], stripe in DARK_TEXT))
            else:
                out.append(paint(ch, BG[key], key in DARK_TEXT))
        return "".join(out)

    def _track(self, game: Game, lay: Layout) -> list[str]:
        on_space: dict[int, list[int]] = {}
        for p, pos in enumerate(game.positions):
            on_space.setdefault(pos, []).append(p)
        gap = " " * GAP
        pad = " " * MARGIN
        pawn_line = lay.height - 1  # bottom line of the block (same line as the label when 1 tall)
        lines: list[str] = []
        for first in range(0, self.count, lay.per_row):
            indexes = range(first, min(first + lay.per_row, self.count))
            lines.append(pad + DIM + gap.join(str(i).center(lay.width) for i in indexes) + RESET + EOL)
            for line_no in range(lay.height):
                cells = (
                    self._cell_line(
                        i, lay.width,
                        self._label(i, lay.width) if line_no == 0 else "",
                        on_space.get(i, []) if line_no == pawn_line else [],
                    )
                    for i in indexes
                )
                lines.append(pad + gap.join(cells) + EOL)
            if lay.spacer:
                lines.append(EOL)
        return lines

    def render(self, game: Game, last: TurnResult | None, message: str = "", extra: list[str] = ()) -> str:
        """The whole screen. `extra` lines (at most `extra_lines` of them) go above the key line."""
        lay = self.layout()
        lines = self._track(game, lay)
        if not lay.spacer:
            lines.append(EOL)
        lines.append(
            f"{BOLD}CANDY LAND{RESET}  turn {game.turn}   draw pile {len(game.deck.draw_pile)}"
            f"  discards {len(game.deck.discards)}  reshuffles {game.deck.reshuffles}{EOL}"
        )
        if last is not None:
            who = player_text(last.player, PLAYER_NAMES[last.player])
            if last.card is None:
                action = f"{who}: {', '.join(last.events)}"
            else:
                action = f"{who} drew {last.card.label()}: {last.start} -> {last.end}"
                if last.events:
                    action += "  (" + "; ".join(last.events) + ")"
            lines.append(action + EOL)
        else:
            lines.append("Shuffled. Player 1 goes first." + EOL)
        finish = self.board.finish
        for p in range(game.num_players):
            note = "  (loses next turn)" if game.lose_next_turn[p] else ""
            marker = "> " if p == game.current and game.winner is None else "  "
            lines.append(f"{marker}{player_text(p, PLAYER_NAMES[p])}  space {game.positions[p]:>3}/{finish}{note}{EOL}")
        lines.extend(line + EOL for line in extra)
        lines.append(f"Key: GO>60 = shortcut to 60   LIC = licorice, lose a turn   pink = pictures{EOL}")
        lines.append((message or "space = pause/resume   + / - = faster/slower   q = quit") + EOL)
        return HOME + "\n".join(lines) + CLEAR_TO_END

    def terminal_too_small(self) -> str | None:
        size = shutil.get_terminal_size((80, 24))
        if self.layout().lines > size.lines - self.reserved:
            return (f"Your terminal ({size.columns}x{size.lines}) is too small to show the whole board. "
                    f"Make the window bigger; the board grows to fill it.")
        return None
