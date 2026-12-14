# Candy Land by the Numbers
Docs 12-06-26 V1 (For questions or comments:  Stephen Witty switty@level500.com)  

### Project Overview:
This project simulates the board game Candy Land to find out what really happens in a game of pure luck: how long games last, and whether the player who goes first has an advantage. The project has two parts: a terminal display that plays games on a colored board so you can watch them, and a batch simulator that plays millions of games with no display and reports the statistics. Both use the same game engine, which follows the standard rules from the printed rulebook of the 2010 Hasbro "Kingdom of Sweet Adventures" edition. The board and the 64-card deck were entered from photos of the real game and are stored in two data files, board.json and cards.json. Every game gets its own random seed, so any run, or any single game, can be played again exactly. The software was written by Claude Code.

<img src="Pics/game_box.jpg" height="250"> <img src="Pics/watch_screen.jpg" height="250">

### Results (1,000,000 games each for 2, 3 and 4 players):
- Going first helps: the first player wins 51.2% of 2-player games, 34.7% of 3-player games, and 26.4% of 4-player games
- An average game takes 31 turns with 2 players, 38 with 3, and 43 with 4 (all players' turns added up)
- Shortest game: 5 turns. Longest: 188 turns
- 3 million games take about 70 seconds

### Reports / Documentation:
- [Presentation](Presentations/Candy_Land_V1_120626.pdf)
- [Video](https://www.youtube.com/watch?v=fKjG0F1z5Vc)
- [Full results](Results/results.txt)

### Rules Used:
- Standard rules from the rulebook
- The deck is reshuffled when it runs out
- Shortcuts are always taken
- Player 1 always goes first

### Usage:
- Needs Python 3.10 or newer, with no extra packages; the display needs a Linux or Mac terminal
- Change to the source directory: cd Source
- Watch a game: python3 watch.py
- Run the statistics: python3 simulate.py --games 1000000 > results.txt

### Command Line Options:
watch.py (the display):
- --players N: 2 to 4 players (default 4)
- --games N: games to play in a row (default 1)
- --delay S: seconds per turn (default 0.01)
- --seed N: replay the same game
- Keys: Space pauses, + / - change the speed, Q quits

simulate.py (the statistics):
- --games N: games per player count (default 100,000)
- --players N [N ...]: player counts to run (default 2 3 4)
- --seed N: repeat a run exactly
