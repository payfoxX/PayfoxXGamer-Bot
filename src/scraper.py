from __future__ import annotations

import csv
import io
import math
import os
import re
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from .config import Config
from .math_models import LegResult, decimal_odds_to_probability


NIGERIA_TIMEZONE = timezone(timedelta(hours=1))


def _tesseract_command() -> str:
    command = shutil.which("tesseract")
    if command:
        return command

    install_dirs = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
    ]
    for install_dir in install_dirs:
        executable = install_dir / "Tesseract-OCR" / "tesseract.exe"
        if executable.is_file():
            return str(executable)

    raise RuntimeError(
        "Tesseract OCR was not found. Install it with "
        "`winget install --id UB-Mannheim.TesseractOCR --exact --source winget`, "
        "then restart the app."
    )


def extract_screenshot_selections(ocr_text: str) -> list[dict]:
    lines = [line.strip() for line in ocr_text.splitlines() if line.strip()]
    selection_pattern = re.compile(
        r"^(?P<pick>.+?)\s*@\s*(?P<odds>\d+(?:\.\d+)?)\s+(?P<market>.+?)\s*$",
        re.IGNORECASE,
    )
    match_pattern = re.compile(r"^(?P<home>.+?)\s+(?:vs?\.?)\s+(?P<away>.+?)$", re.I)
    selections = []

    for index, line in enumerate(lines):
        if re.search(r"\bbet\s+bu\w*\b", line, re.I):
            continue
        parsed = selection_pattern.fullmatch(line)
        if not parsed:
            continue

        match = None
        for direction in (1, -1):
            for distance in range(1, 4):
                nearby_index = index + direction * distance
                if not 0 <= nearby_index < len(lines):
                    break
                if selection_pattern.fullmatch(lines[nearby_index]):
                    break
                team_match = match_pattern.fullmatch(lines[nearby_index])
                if team_match:
                    match = (
                        f"{team_match.group('home').strip()} v "
                        f"{team_match.group('away').strip()}"
                    )
                    break
            if match:
                break

        try:
            odds = float(parsed.group("odds"))
        except ValueError:
            continue
        if odds <= 1:
            continue
        selections.append(
            {
                "match": match,
                "pick": parsed.group("pick").strip(),
                "market": parsed.group("market").strip(),
                "odds": odds,
            }
        )
    return selections


def extract_screenshot_bet_builders(ocr_text: str) -> list[dict]:
    lines = [line.strip() for line in ocr_text.splitlines() if line.strip()]
    header_pattern = re.compile(
        r"\bbet\s+bu\w*\s*@\s*(?P<odds>\d+(?:[.,]\d+)?)",
        re.I,
    )
    match_pattern = re.compile(
        r"^(?P<home>.+?)\s+(?:vs?\.?)\s+(?P<away>.+?)$",
        re.I,
    )
    builders = []
    current = None

    def finish_current() -> None:
        nonlocal current
        if current:
            builders.append(current)
            current = None

    index = 0
    while index < len(lines):
        line = re.sub(r"^[^A-Za-z0-9]+", "", lines[index]).strip()
        header = header_pattern.search(line)
        if header:
            finish_current()
            try:
                odds = float(header.group("odds").replace(",", "."))
            except ValueError:
                index += 1
                continue
            if odds > 1:
                current = {"match": None, "combined_odds": odds, "selections": []}
            index += 1
            continue
        if current is None:
            index += 1
            continue

        match = match_pattern.fullmatch(line)
        if match:
            away = match.group("away").strip()
            if index + 1 < len(lines):
                continuation = re.sub(r"^[^A-Za-z0-9]+", "", lines[index + 1]).strip()
                if (
                    continuation
                    and not header_pattern.search(continuation)
                    and not re.match(r"^\d{1,2}[/-]\d{1,2}\b", continuation)
                    and not re.search(
                        r"\b(over|under|handicap|double chance|total|team total)\b",
                        continuation,
                        re.I,
                    )
                    and not match_pattern.fullmatch(continuation)
                ):
                    away = f"{away} {continuation}"
                    index += 1
            current["match"] = (
                f"{match.group('home').strip()} v {away}"
            )
            finish_current()
            index += 1
            continue

        if (
            len(line) <= 120
            and not re.match(r"^\d{1,2}[/-]\d{1,2}\b", line)
            and not re.search(r"\bbet\s+bu\w*\b", line, re.I)
            and not re.search(
                r"^(multiple|hide match details|stake|pot\.?\s*win|cashout)\b",
                line,
                re.I,
            )
        ):
            current["selections"].append(line)
        index += 1

    finish_current()
    return builders


class BrowserBlockedError(RuntimeError):
    pass


class SportyBetScraper:
    def __init__(self, config: Config):
        self.config = config

    def load_booking_code(self, code: str) -> list[LegResult]:
        code = code.strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{6}", code):
            raise ValueError("Booking code must contain exactly 6 letters or digits.")

        try:
            from playwright.sync_api import sync_playwright
        except ImportError as error:
            raise BrowserBlockedError(
                "Playwright is not installed. Run: py -m pip install -r requirements.txt"
            ) from error

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            try:
                response = page.goto(
                    self.config.sportybet_url,
                    wait_until="domcontentloaded",
                    timeout=45_000,
                )
                page.wait_for_timeout(2_500)
                if response is None or response.status >= 400:
                    raise BrowserBlockedError(
                        f"SportyBet public page returned HTTP {response.status if response else 'unknown'}."
                    )

                page_text = page.locator("body").inner_text(timeout=15_000)
                if re.search(r"captcha|blocked|access denied", page_text, re.I):
                    raise BrowserBlockedError(
                        "SportyBet appears to block automation. Use pasted text or CSV fallback."
                    )

                input_selector = (
                    'input[placeholder="Booking Code"], '
                    'input[placeholder*="booking" i], '
                    'input[placeholder*="code" i]'
                )
                code_input = page.locator(input_selector).first
                code_input.wait_for(timeout=15_000)
                code_input.fill(code)

                load_button = page.get_by_role(
                    "button",
                    name=re.compile(r"^Load$", re.I),
                    exact=True,
                ).first
                load_button.click()
                page.wait_for_timeout(4_000)

                return self._extract_selection_rows(page)
            except BrowserBlockedError:
                raise
            except Exception as error:
                raise BrowserBlockedError(
                    f"Browser scan failed or the public page layout changed: {error}"
                ) from error
            finally:
                browser.close()

    def _extract_selection_rows(self, page) -> list[LegResult]:
        page.wait_for_timeout(2_000)
        body_text = " ".join(page.locator("body").inner_text(timeout=15_000).split())
        if re.search(r"(no bet|invalid booking|booking code.*invalid|code.*not found)", body_text, re.I):
            raise BrowserBlockedError(
                "SportyBet could not load this booking code. It may be invalid or expired."
            )
        candidates = page.locator(".m-list > .m-item")
        legs: list[LegResult] = []
        for index in range(min(candidates.count(), 50)):
            item = candidates.nth(index)
            try:
                match = self._text_from(item, ".m-item-team")
                pick = self._text_from(item, ".m-item-play")
                market = self._text_from(item, ".m-item-market")
                odds_text = self._text_from(item, ".m-item-odds")
            except Exception:
                continue
            if not match or not pick or not market:
                continue

            unavailable = re.search(r"\b(unavailable|suspended)\b", odds_text, re.I)
            odds_match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*", odds_text)
            odds = float(odds_match.group(1)) if odds_match else None
            if odds is not None and odds <= 1:
                odds = None
            try:
                implied = decimal_odds_to_probability(odds) if odds is not None else None
            except ValueError:
                odds = None
                implied = None

            status = "Unavailable" if unavailable else "Unknown"
            reason = (
                "SportyBet marks this selection unavailable"
                if unavailable or odds is None
                else "Stats-tab data is required before probability and edge can be calculated"
            )
            legs.append(
                LegResult(
                    match=match,
                    market=market,
                    pick=pick,
                    odds=odds,
                    status=status,
                    minute=None,
                    probability=None,
                    implied_probability=implied,
                    edge=None,
                    verdict="NOT ENOUGH DATA",
                    reason=reason,
                    data_complete=False,
                )
            )
        if not legs:
            raise BrowserBlockedError(
                "No selections were extracted. The page layout may have changed or "
                "SportyBet may block automation."
            )
        return legs

    @staticmethod
    def _text_from(item, selector: str) -> str:
        locator = item.locator(selector).first
        if locator.count() == 0:
            return ""
        return " ".join(locator.inner_text(timeout=2_000).split())

    def scan_upcoming(self, hours: int | None = None) -> list[LegResult]:
        # Public-page scan with screenshot/CSV fallback available via CLI.
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as error:
            raise BrowserBlockedError("Playwright is not installed.") from error

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            try:
                page.goto(
                    self.config.sportybet_url,
                    wait_until="domcontentloaded",
                    timeout=45_000,
                )
                page.wait_for_timeout(3_000)
                page_text = page.locator("body").inner_text(timeout=15_000)
                if re.search(r"captcha|blocked|access denied", page_text, re.I):
                    raise BrowserBlockedError(
                        "SportyBet blocked the automated browser; no picks will be invented."
                    )
                raise BrowserBlockedError(
                    "Automatic match discovery requires a confirmed public-page selector. "
                    "Use the pasted-text or CSV fallback."
                )
            finally:
                browser.close()

    def scan_live(self) -> list[LegResult]:
        return self.scan_upcoming()

    def read_csv(self, path: str | Path) -> list[LegResult]:
        with open(path, "r", encoding="utf-8-sig", newline="") as file:
            return self.read_csv_text(file.read())

    def read_csv_text(self, text: str) -> list[LegResult]:
        reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
        required = {
            "match",
            "market",
            "pick",
            "odds",
            "status",
            "probability",
            "data_complete",
        }
        headers = {header.strip().lower() for header in (reader.fieldnames or [])}
        missing = required - headers
        if missing:
            raise ValueError(
                "CSV is missing required columns: " + ", ".join(sorted(missing))
            )

        legs: list[LegResult] = []
        for row_number, raw_row in enumerate(reader, start=2):
            row = {
                (key or "").strip().lower(): (value or "").strip()
                for key, value in raw_row.items()
            }
            try:
                odds = float(row["odds"])
                if not math.isfinite(odds) or odds <= 1:
                    raise ValueError("odds must be greater than 1")
                minute = int(row["minute"]) if row.get("minute") else None
                if minute is not None and not 0 <= minute <= 120:
                    raise ValueError("minute must be between 0 and 120")
                status = row["status"] or "Prematch"
                probability = (
                    float(row["probability"])
                    if row.get("probability")
                    else None
                )
                if probability is not None and (
                    not math.isfinite(probability) or not 0 < probability < 1
                ):
                    raise ValueError("probability must be a decimal between 0 and 1")
                data_complete = row.get("data_complete", "").lower() in {
                    "1", "true", "yes"
                }
                kickoff = None
                if row.get("kickoff"):
                    kickoff_text = row["kickoff"].replace("Z", "+00:00")
                    kickoff = datetime.fromisoformat(kickoff_text)
                    if kickoff.tzinfo is None:
                        kickoff = kickoff.replace(tzinfo=NIGERIA_TIMEZONE)
                    else:
                        kickoff = kickoff.astimezone(NIGERIA_TIMEZONE)
                match = row["match"]
                market = row["market"]
                pick = row["pick"]
                if not match or not market or not pick:
                    raise ValueError("match, market, and pick are required")
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(f"Invalid CSV row {row_number}: {error}") from error

            implied = decimal_odds_to_probability(odds)
            edge = probability - implied if probability is not None else None
            legs.append(
                LegResult(
                    match=match,
                    market=market,
                    pick=pick,
                    odds=odds,
                    status=status,
                    minute=minute,
                    probability=probability,
                    implied_probability=implied,
                    edge=edge,
                    verdict="DATA COMPLETE" if data_complete else "NOT ENOUGH DATA",
                    reason=row.get("reason", "")
                    or (
                        "Probability and data completeness were supplied in the CSV"
                        if data_complete
                        else "CSV row is not marked data_complete"
                    ),
                    data_complete=data_complete,
                    kickoff=kickoff,
                    score=row.get("score") or None,
                )
            )
        if not legs:
            raise ValueError("CSV contains no selections")
        return legs

    def read_screenshot(self, path: str | Path) -> str:
        with open(path, "rb") as file:
            return self.read_screenshot_bytes(file.read())

    def read_screenshot_bytes(self, image_bytes: bytes) -> str:
        try:
            import pytesseract
            from PIL import Image, ImageOps
        except ImportError as error:
            raise RuntimeError(
                "Screenshot OCR requires Pillow and pytesseract."
            ) from error
        pytesseract.pytesseract.tesseract_cmd = _tesseract_command()
        with Image.open(io.BytesIO(image_bytes)) as image:
            if image.width * image.height > 20_000_000:
                raise ValueError("Screenshot dimensions exceed the 20-megapixel limit.")
            if image.format not in {"PNG", "JPEG", "WEBP"}:
                raise ValueError("Upload a PNG, JPEG, or WEBP screenshot.")
            gray = ImageOps.autocontrast(image.convert("L"))
            scale = min(3, 1800 / max(gray.width, gray.height))
            if scale > 1:
                gray = gray.resize(
                    (round(gray.width * scale), round(gray.height * scale)),
                    Image.Resampling.LANCZOS,
                )
            split = self._find_screenshot_column_split(gray)
            regions = (
                (
                    gray.crop((0, 0, split + 4, gray.height)),
                    gray.crop((split - 4, 0, gray.width, gray.height)),
                )
                if split is not None
                else (gray,)
            )
            return "\n\n".join(
                pytesseract.image_to_string(region, config="--psm 6").strip()
                for region in regions
            )

    @staticmethod
    def _find_screenshot_column_split(image) -> int | None:
        if image.width < 480 or image.height < 500:
            return None
        projection = image.resize((image.width, 128))
        pixels = projection.load()
        density = [
            sum(pixels[x, y] > 30 for y in range(projection.height))
            / projection.height
            for x in range(projection.width)
        ]
        window = max(3, image.width // 180)
        center_start = round(image.width * 0.46)
        center_end = round(image.width * 0.54)
        side_width = max(24, image.width // 8)
        side_padding = max(window, image.width // 100)
        best_split = None
        best_score = 0.0
        for split in range(center_start, center_end - window + 1):
            left_start = max(0, split - side_width)
            right_end = min(image.width, split + window + side_width)
            left_density = density[
                left_start : max(left_start + 1, split - side_padding)
            ]
            right_start = min(image.width, split + window + side_padding)
            right_density = density[right_start:right_end]
            if not left_density or not right_density:
                continue
            valley = sum(density[split : split + window]) / window
            adjacent_density = min(
                sum(left_density) / len(left_density),
                sum(right_density) / len(right_density),
            )
            if adjacent_density < 0.008 or valley >= adjacent_density * 0.55:
                continue
            score = adjacent_density / (valley + 0.001)
            if score > best_score:
                best_split = split
                best_score = score
        if best_split is None:
            return None
        return best_split + window // 2

    def polite_delay(self) -> None:
        time.sleep(max(60, self.config.live_scan_interval_seconds))
