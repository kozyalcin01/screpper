from __future__ import annotations

import csv
import re
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from threading import Event
from typing import Callable, Dict, List, Optional

from selenium import webdriver
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    InvalidSessionIdException,
    JavascriptException,
    NoSuchElementException,
    NoSuchWindowException,
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver import ChromeOptions
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager


PICKER_SCRIPT = r"""
(function () {
  if (window.__visualPickerInstalled) { return true; }
  window.__visualPickerInstalled = true;
  function removeCommonBlockers() {
    const blockerSelectors = [
      "[id*='cookie' i]",
      "[class*='cookie' i]",
      "[id*='consent' i]",
      "[class*='consent' i]",
      "[id*='gdpr' i]",
      "[class*='gdpr' i]",
      "[id*='modal' i]",
      "[class*='modal' i]",
      "[id*='popup' i]",
      "[class*='popup' i]",
      "[aria-modal='true']",
      "[role='dialog']",
      "iframe[id*='sp_message_iframe']",
      "iframe[src*='consent']",
      "iframe[src*='cookie']"
    ];
    let removed = 0;
    blockerSelectors.forEach(function (selector) {
      try {
        document.querySelectorAll(selector).forEach(function (node) {
          if (!node) { return; }
          const style = window.getComputedStyle(node);
          const rect = node.getBoundingClientRect();
          const looksBlocking =
            style.position === "fixed" ||
            style.position === "sticky" ||
            rect.width > window.innerWidth * 0.3 ||
            rect.height > window.innerHeight * 0.2;
          if (!looksBlocking) { return; }
          node.style.setProperty("display", "none", "important");
          node.style.setProperty("visibility", "hidden", "important");
          node.setAttribute("data-visual-picker-hidden", "1");
          removed += 1;
        });
      } catch (e) {}
    });
    try {
      document.documentElement.style.setProperty("overflow", "auto", "important");
      document.body.style.setProperty("overflow", "auto", "important");
    } catch (e) {}
    return removed;
  }
  function safeCssEscape(value) {
    if (window.CSS && window.CSS.escape) { return window.CSS.escape(value); }
    return String(value).replace(/[^a-zA-Z0-9_\u00A0-\uFFFF-]/g, function (ch) { return "\\" + ch; });
  }
  function isVisible(el) {
    if (!el || el.nodeType !== 1) { return false; }
    const style = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return style.display !== "none" && style.visibility !== "hidden" && rect.width > 0 && rect.height > 0;
  }
  function textFor(el) {
    if (!el) { return ""; }
    return (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();
  }
  function nthOfTypeSegment(el) {
    const tag = el.tagName.toLowerCase();
    let index = 1;
    let sibling = el;
    while ((sibling = sibling.previousElementSibling)) {
      if (sibling.tagName.toLowerCase() === tag) { index += 1; }
    }
    return tag + ":nth-of-type(" + index + ")";
  }
  function usefulClasses(el) {
    const deny = /^(active|selected|hover|focus|visited|open|close|show|hide|disabled|enabled|current|loading|ng-|react-|vue-|ember-)/i;
    return Array.from(el.classList || []).filter(function (cls) { return cls && cls.length < 40 && !deny.test(cls); }).slice(0, 3);
  }
  function stableSegment(el) {
    if (el.id) { return "#" + safeCssEscape(el.id); }
    const tag = el.tagName.toLowerCase();
    const attrs = ["data-testid", "data-test", "data-qa", "data-role", "data-id", "aria-label", "name", "title", "rel"];
    for (const attr of attrs) {
      const value = el.getAttribute(attr);
      if (value && value.length < 80) { return tag + "[" + attr + '="' + value.replace(/"/g, '\\"') + '"]'; }
    }
    const classes = usefulClasses(el);
    if (classes.length) { return tag + "." + classes.map(safeCssEscape).join("."); }
    return tag;
  }
  function uniqueSelector(el) {
    if (!el || el.nodeType !== 1) { return ""; }
    if (el.id) {
      const byId = "#" + safeCssEscape(el.id);
      if (document.querySelectorAll(byId).length === 1) { return byId; }
    }
    const segments = [];
    let node = el;
    while (node && node.nodeType === 1 && node !== document.body) {
      let segment = stableSegment(node);
      try {
        const joined = [segment].concat(segments).join(" > ");
        if (document.querySelectorAll(joined).length > 1) { segment = nthOfTypeSegment(node); }
      } catch (e) {
        segment = nthOfTypeSegment(node);
      }
      segments.unshift(segment);
      const selector = segments.join(" > ");
      try {
        if (document.querySelectorAll(selector).length === 1) { return selector; }
      } catch (e) {}
      node = node.parentElement;
    }
    return segments.join(" > ");
  }
  function reusableSelector(el) {
    if (!el || el.nodeType !== 1) { return ""; }
    let selector = stableSegment(el);
    try {
      const count = document.querySelectorAll(selector).length;
      if (count >= 1 && count <= 20) { return selector; }
    } catch (e) {}
    let node = el;
    const segments = [];
    while (node && node.nodeType === 1 && node !== document.body) {
      segments.unshift(stableSegment(node));
      selector = segments.join(" > ");
      try {
        const count = document.querySelectorAll(selector).length;
        if (count >= 1 && count <= 20) { return selector; }
      } catch (e) {}
      node = node.parentElement;
    }
    return uniqueSelector(el);
  }
  function findRowContainer(el) {
    let node = el;
    while (node && node.nodeType === 1 && node !== document.body) {
      const selector = reusableSelector(node);
      try {
        const matches = document.querySelectorAll(selector);
        if (matches.length >= 2 && matches.length <= 200 && isVisible(node)) {
          return { element: node, selector: selector, count: matches.length };
        }
      } catch (e) {}
      node = node.parentElement;
    }
    return null;
  }
  function relativeSelector(root, el) {
    if (!root || !el || root === el) { return ":scope"; }
    const segments = [];
    let node = el;
    while (node && node !== root && node.nodeType === 1) {
      let segment = stableSegment(node);
      const parent = node.parentElement;
      if (parent) {
        try {
          const peers = Array.from(parent.children).filter(function (child) { return child.matches(segment); });
          if (peers.length > 1) { segment = nthOfTypeSegment(node); }
        } catch (e) {
          segment = nthOfTypeSegment(node);
        }
      }
      segments.unshift(segment);
      node = node.parentElement;
    }
    return segments.join(" > ");
  }
  function isDisabledLike(el) {
    if (!el) { return false; }
    return el.hasAttribute("disabled") || el.getAttribute("aria-disabled") === "true" || el.classList.contains("disabled") || el.classList.contains("is-disabled");
  }
  window.visualPickerState = { status: "selecting_data", mode: "data", selections: [], next_button: null, hidden_blockers: 0 };
  const overlay = document.createElement("div");
  overlay.style.position = "fixed";
  overlay.style.top = "12px";
  overlay.style.right = "12px";
  overlay.style.zIndex = "2147483647";
  overlay.style.width = "340px";
  overlay.style.padding = "14px";
  overlay.style.background = "rgba(15, 23, 42, 0.96)";
  overlay.style.color = "#f8fafc";
  overlay.style.font = "13px/1.45 Arial, sans-serif";
  overlay.style.borderRadius = "12px";
  overlay.style.boxShadow = "0 10px 30px rgba(0,0,0,0.35)";
  const title = document.createElement("div");
  title.style.fontWeight = "700";
  title.style.marginBottom = "8px";
  title.textContent = "Visual Picker";
  const instructions = document.createElement("div");
  instructions.style.marginBottom = "10px";
  instructions.textContent = "Click fields and name them.";
  const list = document.createElement("div");
  list.style.maxHeight = "160px";
  list.style.overflow = "auto";
  list.style.padding = "8px";
  list.style.background = "rgba(255,255,255,0.06)";
  list.style.borderRadius = "8px";
  list.style.marginBottom = "10px";
  const row = document.createElement("div");
  row.style.display = "flex";
  row.style.gap = "8px";
  function makeButton(label, bg) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = label;
    btn.style.flex = "1";
    btn.style.padding = "10px";
    btn.style.border = "0";
    btn.style.borderRadius = "8px";
    btn.style.cursor = "pointer";
    btn.style.background = bg;
    btn.style.color = "#fff";
    return btn;
  }
  const doneButton = makeButton("Done Fields", "#2563eb");
  const clearButton = makeButton("Clear Popups", "#7c3aed");
  const skipButton = makeButton("No Pagination", "#475569");
  const cancelButton = makeButton("Cancel", "#b91c1c");
  const highlight = document.createElement("div");
  highlight.style.position = "fixed";
  highlight.style.zIndex = "2147483646";
  highlight.style.pointerEvents = "none";
  highlight.style.border = "2px solid #22c55e";
  highlight.style.background = "rgba(34,197,94,0.15)";
  highlight.style.borderRadius = "6px";
  highlight.style.display = "none";
  function updateList() {
    const state = window.visualPickerState;
    const parts = [];
    if (state.selections.length) {
      state.selections.forEach(function (item, index) {
        parts.push("<div style='margin-bottom:6px'><strong>" + (index + 1) + ". " + item.label.replace(/</g, "&lt;") + "</strong><br><span style='opacity:.85'>" + (item.sample_text || "").replace(/</g, "&lt;").slice(0, 120) + "</span></div>");
      });
    } else {
      parts.push("<div style='opacity:.8'>No fields selected yet.</div>");
    }
    if (state.next_button) {
      parts.push("<hr style='border-color:rgba(255,255,255,.12)'><div><strong>Next Button</strong><br><span style='opacity:.85'>" + state.next_button.selector.replace(/</g, "&lt;") + "</span></div>");
    }
    if (state.hidden_blockers) {
      parts.push("<hr style='border-color:rgba(255,255,255,.12)'><div><strong>Hidden blockers:</strong> " + state.hidden_blockers + "</div>");
    }
    list.innerHTML = parts.join("");
  }
  function setMode(mode) {
    const state = window.visualPickerState;
    state.mode = mode;
    state.status = mode === "data" ? "selecting_data" : "awaiting_next";
    instructions.textContent = mode === "data" ? "Click fields and name them." : "Click the next page button or choose no pagination.";
    doneButton.style.display = mode === "data" ? "block" : "none";
    skipButton.style.display = mode === "next" ? "block" : "none";
    updateList();
  }
  function finish(status) {
    window.visualPickerState.status = status;
    highlight.style.display = "none";
  }
  doneButton.addEventListener("click", function () {
    if (!window.visualPickerState.selections.length) { window.alert("Select at least one field."); return; }
    setMode("next");
  });
  clearButton.addEventListener("click", function () {
    const removed = removeCommonBlockers();
    window.visualPickerState.hidden_blockers += removed;
    updateList();
    if (!removed) {
      window.alert("No common popup was auto-hidden. Close the blocker manually if it is site-specific.");
    }
  });
  skipButton.addEventListener("click", function () {
    window.visualPickerState.next_button = null;
    finish("complete");
    updateList();
  });
  cancelButton.addEventListener("click", function () { finish("cancelled"); });
  row.appendChild(doneButton);
  row.appendChild(clearButton);
  row.appendChild(skipButton);
  row.appendChild(cancelButton);
  overlay.appendChild(title);
  overlay.appendChild(instructions);
  overlay.appendChild(list);
  overlay.appendChild(row);
  document.documentElement.appendChild(overlay);
  document.documentElement.appendChild(highlight);
  function updateHighlight(el) {
    if (!el || overlay.contains(el)) { highlight.style.display = "none"; return; }
    const rect = el.getBoundingClientRect();
    highlight.style.display = "block";
    highlight.style.left = rect.left + "px";
    highlight.style.top = rect.top + "px";
    highlight.style.width = rect.width + "px";
    highlight.style.height = rect.height + "px";
  }
  document.addEventListener("mousemove", function (event) { updateHighlight(event.target); }, true);
  document.addEventListener("click", function (event) {
    const state = window.visualPickerState;
    if (state.status === "complete" || state.status === "cancelled") { return; }
    const target = event.target;
    if (overlay.contains(target) || !isVisible(target)) { return; }
    event.preventDefault();
    event.stopPropagation();
    if (state.mode === "data") {
      const label = window.prompt("Column label:", "Field " + (state.selections.length + 1));
      if (!label) { return; }
      const rowInfo = findRowContainer(target);
      state.selections.push({
        label: label.trim(),
        selector: uniqueSelector(target),
        reusable_selector: reusableSelector(target),
        row_selector: rowInfo ? rowInfo.selector : "",
        relative_selector: rowInfo ? relativeSelector(rowInfo.element, target) : "",
        sample_text: textFor(target)
      });
      updateList();
      return;
    }
    state.next_button = {
      selector: reusableSelector(target) || uniqueSelector(target),
      unique_selector: uniqueSelector(target),
      disabled: isDisabledLike(target),
      sample_text: textFor(target)
    };
    updateList();
    finish("complete");
  }, true);
  window.visualPickerState.hidden_blockers = removeCommonBlockers();
  setMode("data");
  updateList();
  return true;
})();
"""


@dataclass
class SelectionField:
    label: str
    selector: str
    reusable_selector: str
    row_selector: str
    relative_selector: str
    sample_text: str


def build_driver(headless: bool) -> webdriver.Chrome:
    options = ChromeOptions()
    options.add_argument("--window-size=1440,1000")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-notifications")
    options.add_argument("--lang=tr-TR")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    if headless:
        options.add_argument("--headless=new")
    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)
    driver.set_page_load_timeout(60)
    return driver


def wait_for_page_ready(driver: webdriver.Chrome, timeout: int = 20) -> None:
    WebDriverWait(driver, timeout).until(
        lambda d: d.execute_script("return document.readyState") == "complete"
    )


def poll_picker_state(driver: webdriver.Chrome, timeout: int = 1800) -> Optional[Dict]:
    start = time.time()
    while time.time() - start < timeout:
        try:
            state = driver.execute_script("return window.visualPickerState || null;")
        except (InvalidSessionIdException, NoSuchWindowException, WebDriverException) as exc:
            raise RuntimeError(
                "Browser connection was lost during field selection. "
                "The Chrome window may have been closed or crashed. "
                "Please reopen Configure Fields and try again."
            ) from exc
        if state and state.get("status") in {"complete", "cancelled"}:
            return state
        time.sleep(0.5)
    raise TimeoutError("Timed out waiting for selector capture.")


def friendly_webdriver_error(exc: Exception) -> str:
    message = str(exc or "").strip()
    lowered = message.lower()

    if any(token in lowered for token in ["invalid session id", "not connected to devtools", "session deleted"]):
        return (
            "Chrome oturumu seçim sırasında koptu. Tarayıcı penceresi kapanmış, çökmiş "
            "veya DevTools bağlantısı düşmüş olabilir. 'Configure Fields' işlemini yeniden başlatıp tekrar deneyin."
        )

    if "timed out waiting for selector capture" in lowered:
        return "Alan seçimi zaman aşımına uğradı. Picker'ı yeniden açıp işlemi tekrar deneyin."

    return message


def safe_text(element) -> str:
    try:
        return " ".join((element.text or "").split()).strip()
    except StaleElementReferenceException:
        return ""


def element_text_via_js(driver: webdriver.Chrome, element) -> str:
    try:
        value = driver.execute_script(
            "return (arguments[0].innerText || arguments[0].textContent || '').replace(/\\s+/g, ' ').trim();",
            element,
        )
        return value or ""
    except JavascriptException:
        return safe_text(element)


def extract_global_texts(driver: webdriver.Chrome, selector: str) -> List[str]:
    script = """
        const nodes = Array.from(document.querySelectorAll(arguments[0]));
        return nodes.map(node => (node.innerText || node.textContent || '').replace(/\\s+/g, ' ').trim()).filter(Boolean);
    """
    try:
        return driver.execute_script(script, selector) or []
    except JavascriptException:
        return []


def normalize_rows(rows: List[Dict[str, str]], headers: List[str]) -> List[Dict[str, str]]:
    return [{header: row.get(header, "") for header in headers} for row in rows]


def slugify_filename_part(value: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower())
    return normalized.strip("_") or "rapor"


def determine_base_row_selector(fields: List[SelectionField]) -> Optional[str]:
    candidates = [field.row_selector for field in fields if field.row_selector]
    if not candidates:
        return None
    return Counter(candidates).most_common(1)[0][0]


def scrape_using_rows(
    driver: webdriver.Chrome,
    fields: List[SelectionField],
    row_selector: str,
    log: Callable[[str], None],
) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    WebDriverWait(driver, 15).until(lambda d: len(d.find_elements(By.CSS_SELECTOR, row_selector)) > 0)
    row_elements = driver.find_elements(By.CSS_SELECTOR, row_selector)
    log(f"{len(row_elements)} row container detected.")

    for row_element in row_elements:
        row_data: Dict[str, str] = {}
        for field in fields:
            text_value = ""
            try:
                if field.relative_selector and field.row_selector == row_selector:
                    matches = row_element.find_elements(By.CSS_SELECTOR, field.relative_selector)
                else:
                    matches = row_element.find_elements(By.CSS_SELECTOR, field.reusable_selector or field.selector)
                    if not matches:
                        matches = row_element.find_elements(By.CSS_SELECTOR, field.selector)
                for match in matches:
                    text_value = element_text_via_js(driver, match)
                    if text_value:
                        break
            except (StaleElementReferenceException, NoSuchElementException):
                text_value = ""
            row_data[field.label] = text_value
        if any(value.strip() for value in row_data.values()):
            rows.append(row_data)
    return rows


def scrape_using_global_alignment(
    driver: webdriver.Chrome,
    fields: List[SelectionField],
    log: Callable[[str], None],
) -> List[Dict[str, str]]:
    columns: Dict[str, List[str]] = {}
    for field in fields:
        texts = extract_global_texts(driver, field.reusable_selector or field.selector)
        if not texts:
            texts = extract_global_texts(driver, field.selector)
        columns[field.label] = texts
        log(f"Collected {len(texts)} values for '{field.label}'.")

    max_len = max((len(values) for values in columns.values()), default=0)
    rows: List[Dict[str, str]] = []
    for index in range(max_len):
        row = {
            field.label: columns.get(field.label, [])[index] if index < len(columns.get(field.label, [])) else ""
            for field in fields
        }
        if any(value.strip() for value in row.values()):
            rows.append(row)
    return rows


def find_clickable_next(driver: webdriver.Chrome, selector: str):
    elements = driver.find_elements(By.CSS_SELECTOR, selector)
    for element in elements:
        try:
            if not element.is_displayed():
                continue
            aria_disabled = (element.get_attribute("aria-disabled") or "").lower() == "true"
            disabled_attr = element.get_attribute("disabled") is not None
            classes = element.get_attribute("class") or ""
            class_disabled = "disabled" in classes.lower()
            if aria_disabled or disabled_attr or class_disabled:
                continue
            return element
        except StaleElementReferenceException:
            continue
    return None


def wait_for_page_change(driver: webdriver.Chrome, previous_url: str, previous_signature: str, timeout: int = 15) -> None:
    def changed(drv: webdriver.Chrome) -> bool:
        current_url = drv.current_url
        current_signature = drv.execute_script("return document.body ? document.body.innerText.slice(0, 1500) : '';")
        return current_url != previous_url or current_signature != previous_signature

    WebDriverWait(driver, timeout).until(changed)
    wait_for_page_ready(driver, timeout=timeout)


def write_csv_file(headers: List[str], rows: List[Dict[str, str]], output_dir: Path, prefix: str) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    output_path = output_dir / filename
    with output_path.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=headers)
        writer.writeheader()
        writer.writerows(normalize_rows(rows, headers))
    return output_path


def run_site_scrape(config: Dict, log: Callable[[str], None], cancel_event: Event) -> Dict[str, str | int]:
    fields = [
        SelectionField(
            label=item["label"],
            selector=item["selector"],
            reusable_selector=item.get("reusable_selector", ""),
            row_selector=item.get("row_selector", ""),
            relative_selector=item.get("relative_selector", ""),
            sample_text=item.get("sample_text", ""),
        )
        for item in config["fields"]
    ]
    if not fields:
        raise RuntimeError("No tracked fields configured for this site.")

    next_selector = config.get("next_selector") or ""
    row_selector = determine_base_row_selector(fields)
    max_pages = int(config["max_pages"])
    output_dir = Path(config["output_dir"])
    driver = None
    all_rows: List[Dict[str, str]] = []

    try:
        log(f"Launching browser for {config['site_name']}.")
        driver = build_driver(headless=True)
        driver.get(config["url"])
        wait_for_page_ready(driver)

        for page_number in range(1, max_pages + 1):
            if cancel_event.is_set():
                raise RuntimeError("Run cancelled by user.")

            log(f"Scraping {config['site_name']} page {page_number}/{max_pages}.")
            page_rows: List[Dict[str, str]]
            if row_selector:
                try:
                    page_rows = scrape_using_rows(driver, fields, row_selector, log)
                except TimeoutException:
                    log("Row selector failed. Falling back to aligned capture.")
                    page_rows = scrape_using_global_alignment(driver, fields, log)
            else:
                page_rows = scrape_using_global_alignment(driver, fields, log)

            if page_rows:
                all_rows.extend(page_rows)
                log(f"Added {len(page_rows)} rows from {config['site_name']}.")
            else:
                log(f"No rows found for {config['site_name']} on this page.")

            if not next_selector or page_number >= max_pages:
                break

            next_button = find_clickable_next(driver, next_selector)
            if not next_button:
                log("Next page button not clickable anymore. Pagination stopped.")
                break

            previous_url = driver.current_url
            previous_signature = driver.execute_script("return document.body ? document.body.innerText.slice(0, 1500) : '';")
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", next_button)
            try:
                WebDriverWait(driver, 10).until(EC.element_to_be_clickable(next_button))
                next_button.click()
            except (ElementClickInterceptedException, TimeoutException, StaleElementReferenceException):
                driver.execute_script("arguments[0].click();", next_button)
            wait_for_page_change(driver, previous_url, previous_signature)
            time.sleep(1)

        if not all_rows:
            raise RuntimeError("No data scraped from site.")

        headers = [field.label for field in fields]
        raw_csv = write_csv_file(headers, all_rows, output_dir, "scraped_data")
        return {"raw_csv": str(raw_csv), "row_count": len(all_rows)}
    finally:
        if driver:
            driver.quit()
