import os
from datetime import datetime, timedelta
from html import escape
from itertools import groupby

from waterh.store import DEFAULT_GOAL_ML
from waterh.sync import SyncResult


def describe_sync(last: SyncResult | None) -> str:
    if not last:
        return "Bottle not checked yet"
    at = last.at[11:16]
    if last.error:
        return f"Sync failed at {at}: {last.error}"
    if last.sparky_error:
        return f"SparkyFitness sync failed at {at}: {last.sparky_error}"
    return f"Bottle checked at {at}"


def render_history(drinks: list[tuple[datetime, int]]) -> str:
    if not drinks:
        return "<p>No sips yet. Take a drink and wait for the next sync.</p>"
    sections = []
    for day, group in groupby(sorted(drinks, reverse=True), key=lambda drink: drink[0].date()):
        sips = list(group)
        items = "".join(f"<li><time>{at:%H:%M}</time><b>{amount} ml</b></li>" for at, amount in sips)
        total = sum(amount for _, amount in sips)
        sections.append(f"<h3>{day:%A %d %B}<span>{total} ml</span></h3><ul>{items}</ul>")
    return "".join(sections)


def render_graph(values: list[int], today, goal: int) -> str:
    labels = [f"{today - timedelta(days=offset):%a %d %b}" for offset in range(6, -1, -1)]
    peak = max(values)
    scale = max(peak, goal)
    bars = []
    for i, amount in enumerate(values):
        if not amount:
            bars.append('<span class="slot"></span>')
            continue
        tip = f"{labels[i]}: {amount} ml"
        center = 100 * (i + .5) / len(values)
        bars.append(
            f'<span class="slot" tabindex="0" role="img" aria-label="{tip}" data-tip="{tip}" '
            f'style="--height:{100 * amount / scale:.3f}%;--center:{center:.2f}%"></span>'
        )
    axis = "".join(f"<span>{label[:3]}</span>" for label in labels)
    return (
        f'<figure class="graph"><figcaption>Last 7 days<span>Peak: {peak} ml</span></figcaption>'
        f'<div class="plot">{"".join(bars)}'
        f'<span class="goal-line" style="bottom:{100 * goal / scale:.3f}%"></span></div>'
        f'<div class="axis" aria-hidden="true">{axis}</div>'
        f'<div class="goal">Goal: {goal:,} ml</div></figure>'
    )


def icon(path: str) -> str:
    return ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"'
            f' stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{path}</svg>')


REFRESH_ICON = icon('<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/>')
SETTINGS_ICON = icon('<path d="M4 7h10m4 0h2M4 17h2m4 0h10"/><circle cx="16" cy="7" r="2"/>'
                     '<circle cx="8" cy="17" r="2"/>')
BACK_ICON = icon('<path d="M19 12H5m7-7-7 7 7 7"/>')


def layout(title: str, actions: str, body: str) -> str:
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width"><title>{title}</title>'
        '<link rel="icon" href="/static/brand/icon.webp"><link rel="stylesheet" href="/static/style.css">'
        f'<header><img src="/static/brand/icon.webp" alt=""><strong>{title}</strong>{actions}</header>'
        f'<main>{body}</main></html>'
    )


def render_settings(logged_in: bool, sparky_url: str | None, mac: str | None, message: str = "",
                    goal: int = DEFAULT_GOAL_ML) -> str:
    back = f'<a class="round" href="/" aria-label="Back">{BACK_ICON}</a>'
    if not logged_in:
        return layout("Settings", back, '<p>Log in on the <a href="/">front page</a> to see your settings.</p>')
    account = '<form class="stack" method="post" action="/logout"><button>Log out</button></form>'
    notice = f'<p class="notice" role="alert">{escape(message)}</p>' if message else ""
    if sparky_url:
        sparky_box = (f"<p>Connected to {escape(sparky_url)}</p>"
                      '<form class="stack" method="post" action="/settings/sparky/disconnect">'
                      "<button>Disconnect</button></form>")
    else:
        sparky_box = ('<form class="stack" method="post" action="/settings/sparky">'
                      '<input name="url" type="url" placeholder="Server address, like http://192.168.1.10:3004"'
                      ' aria-label="SparkyFitness address" required>'
                      '<input name="token" type="password" placeholder="API key" aria-label="SparkyFitness API key"'
                      ' autocomplete="off" required><button>Save</button></form>')
    opened = " open" if message else ""
    bottle_box = "<p>No bottle found yet</p>" if not mac else (
        f"<p>MAC {escape(mac)}</p>"
        '<form class="stack" method="post" action="/settings/bottle/forget"><button>Forget bottle</button></form>')
    return layout("Settings", back,
                  '<details><summary>Daily water goal (ml)</summary>'
                  '<form class="stack" method="post" action="/settings/goal">'
                  '<label for="goal">Millilitres per day</label>'
                  f'<input id="goal" name="ml" type="number" min="1" max="99999" value="{goal}" required>'
                  '<button>Save goal</button></form></details>'
                  f"{notice}<details{opened}><summary>SparkyFitness</summary>{sparky_box}</details>"
                  f"<details><summary>Bottle</summary>{bottle_box}</details>"
                  f"<details><summary>WaterH account</summary>{account}</details>"
                  f'<footer><span>Version {escape(os.getenv("APP_VERSION", "dev"))}</span>'
                  '<a href="https://github.com/yazdipour/waterh-bridge">GitHub</a>'
                  '<a href="https://github.com/sponsors/yazdipour">Donate ♥</a></footer>')


def render(logged_in: bool, drinks: list[tuple[datetime, int]], today, last: SyncResult | None,
           message: str = "", goal: int = DEFAULT_GOAL_ML) -> str:
    actions = (
        f'<form method="post" action="/refresh"><button class="round" aria-label="Refresh">{REFRESH_ICON}</button></form>'
        f'<a class="round" href="/settings" aria-label="Settings">{SETTINGS_ICON}</a>')
    login = "" if logged_in else (
        '<form class="login" method="post" action="/login">'
        '<input name="email" type="email" placeholder="Email" aria-label="Email" autocomplete="username" required>'
        '<input name="password" type="password" placeholder="Password" aria-label="Password"'
        ' autocomplete="current-password" required><button>Log in</button></form>')
    notice = f'<p class="notice" role="alert">{escape(message)}</p>' if message else ""
    if not logged_in:
        return layout("WaterH", actions, f"{notice}{login}")
    days = [0] * 7
    for at, amount in drinks:
        age = (today - at.date()).days
        if 0 <= age < 7:
            days[6 - age] += amount
    return layout("WaterH", actions, (
        f'{notice}<section class="today"><div><h2>Today: {days[-1]} ml</h2>'
        f'<p>{escape(describe_sync(last))}</p></div>'
        '<img src="/static/brand/bottle.png" alt="WaterH Boost bottle"></section>'
        f'{render_graph(days, today, goal)}{render_history(drinks)}'
    ))
