"""Shared appearance for figures and animations.

Colours and axis style live here so that stills and animations do not drift
apart. The assignment is the same throughout: blue is reality, orange the
simulation, green a reference or the expected behaviour, red a manoeuvre or a
deviation.

This module deliberately sets no matplotlib backend. A script that only
writes files chooses "Agg"; the live preview, by contrast, needs an
interactive backend, and an Agg forced here would make it impossible.
"""

BACKGROUND = "#111318"
FOREGROUND = "#e8e8ea"
GRID = "#2a2d35"

REAL = "#4da3ff"
SIMULATED = "#ff9d4d"
ACCENT = "#5ddba0"
WARN = "#ff6b6b"


def style_axes(axes, title, xlabel, ylabel):
    """Sets background, labelling and grid to the shared scheme."""
    axes.set_facecolor(BACKGROUND)
    axes.set_title(title, color=FOREGROUND, fontsize=13, pad=12)
    axes.set_xlabel(xlabel, color=FOREGROUND, fontsize=10)
    axes.set_ylabel(ylabel, color=FOREGROUND, fontsize=10)
    axes.tick_params(colors=FOREGROUND, labelsize=9)
    axes.grid(True, color=GRID, linewidth=0.6)
    for spine in axes.spines.values():
        spine.set_color(GRID)


def style_legend(axes, **kwargs):
    """Legend in the dark scheme; matplotlib otherwise colours the text black."""
    legend = axes.legend(facecolor=BACKGROUND, edgecolor=GRID, fontsize=9, **kwargs)
    for text in legend.get_texts():
        text.set_color(FOREGROUND)
    return legend
