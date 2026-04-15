import csv
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional

import schedule
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

from selenium import webdriver
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    JavascriptException,
    NoSuchElementException,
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


FINAL_REPORT_HEADERS = ["Rapor Tarihi", "Banka Adı", "Ürün Adı", "Faiz Oranı"]
BANK_BY_PRODUCT = {
    "Vadeli Hesap TL": "Fibabanka",
    "Oksijen Hesap": "Odea",
    "Kazandıran Günlük Hesap": "DenizBank",
    "Marifetli Hesap": "TEB",
    "Turuncu Hesap": "ING",
    "Dinamik Kazandıran Hesap": "Anadolubank",
    "Kiraz Hesap": "HSBC",
    "Salkım Hesap": "Alternatif Bank",
    "ON Plus": "Burgan Bank",
    "Renkli Hesap": "QNB",
    "VOV Hesap": "Şekerbank",
    "E-Mevduat": "Garanti BBVA",
    "E-Vadeli Mevduat Hesabı": "Akbank",
    "Günlük Vadeli Hesap": "Halkbank",
    "Sınırsız Hesap TL": "Türkiye İş Bankası",
    "Yeni Vadeli Mevduat Hesap": "Yapı Kredi",
    "Avantajlı Hesap": "Albaraka Türk",
    "Serbest Plus Hesap": "ICBC Turkey",
    "Standart Vadeli Hesap": "Ziraat Bankası",
    "Vadeli TL Mevduat Hesabı": "VakıfBank",
    "Vadeli Hesap": "Kuveyt Türk",
    "Kaptan Hesap": "Türkiye Finans",
    "N Kolay Bono": "Aktif Bank",
    "Vadeli TL Hesabı": "CEPTETEB",
    "Anında Günlük Hesap": "Enpara",
    "E-Mevduat Hesap": "Garanti BBVA",
    "E-Mevduat Hesabı": "Garanti BBVA",
}
PRODUCT_RATE_PATTERN = re.compile(r"%(?P<rate>\d+(?:,\d+)?)\s+(?:Faiz|Kar Payı)\s+Oranı", re.I)


PICKER_SCRIPT = r"""
(function () {
  if (window.__visualPickerInstalled) {
    return true;
  }
  window.__visualPickerInstalled = true;

  function safeCssEscape(value) {
    if (window.CSS && window.CSS.escape) {
      return window.CSS.escape(value);
    }
    return String(value).replace(/[^a-zA-Z0-9_\u00A0-\uFFFF-]/g, function (ch) {
      return "\\" + ch;
    });
  }

  function isVisible(el) {
    if (!el || el.nodeType !== 1) {
      return false;
    }
    const style = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return (
      style.display !== "none" &&
      style.visibility !== "hidden" &&
      rect.width > 0 &&
      rect.height > 0
    );
  }

  function textFor(el) {
    if (!el) {
      return "";
    }
    return (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();
  }

  function nthOfTypeSegment(el) {
    const tag = el.tagName.toLowerCase();
    let index = 1;
    let sibling = el;
    while ((sibling = sibling.previousElementSibling)) {
      if (sibling.tagName.toLowerCase() === tag) {
        index += 1;
      }
    }
    return tag + ":nth-of-type(" + index + ")";
  }

  function usefulClasses(el) {
    const deny = /^(active|selected|hover|focus|visited|open|close|show|hide|disabled|enabled|current|loading|ng-|react-|vue-|ember-)/i;
    return Array.from(el.classList || [])
      .filter(function (cls) {
        return cls && cls.length < 40 && !deny.test(cls);
      })
      .slice(0, 3);
  }

  function stableSegment(el) {
    if (el.id) {
      return "#" + safeCssEscape(el.id);
    }

    const tag = el.tagName.toLowerCase();
    const attrs = ["data-testid", "data-test", "data-qa", "data-role", "data-id", "aria-label", "name", "title", "rel"];
    for (const attr of attrs) {
      const value = el.getAttribute(attr);
      if (value && value.length < 80) {
        return tag + "[" + attr + '="' + value.replace(/"/g, '\\"') + '"]';
      }
    }

    const classes = usefulClasses(el);
    if (classes.length) {
      return tag + "." + classes.map(safeCssEscape).join(".");
    }

    return tag;
  }

  function uniqueSelector(el) {
    if (!el || el.nodeType !== 1) {
      return "";
    }
    if (el.id) {
      const byId = "#" + safeCssEscape(el.id);
      if (document.querySelectorAll(byId).length === 1) {
        return byId;
      }
    }

    const segments = [];
    let node = el;
    while (node && node.nodeType === 1 && node !== document.body) {
      let segment = stableSegment(node);
      try {
        const joined = [segment].concat(segments).join(" > ");
        if (document.querySelectorAll(joined).length > 1) {
          segment = nthOfTypeSegment(node);
        }
      } catch (e) {
        segment = nthOfTypeSegment(node);
      }
      segments.unshift(segment);
      const selector = segments.join(" > ");
      try {
        if (document.querySelectorAll(selector).length === 1) {
          return selector;
        }
      } catch (e) {}
      node = node.parentElement;
    }
    return segments.join(" > ");
  }

  function reusableSelector(el) {
    if (!el || el.nodeType !== 1) {
      return "";
    }
    let selector = stableSegment(el);
    try {
      const count = document.querySelectorAll(selector).length;
      if (count >= 1 && count <= 20) {
        return selector;
      }
    } catch (e) {}

    let node = el;
    const segments = [];
    while (node && node.nodeType === 1 && node !== document.body) {
      segments.unshift(stableSegment(node));
      selector = segments.join(" > ");
      try {
        const count = document.querySelectorAll(selector).length;
        if (count >= 1 && count <= 20) {
          return selector;
        }
      } catch (e) {}
      node = node.parentElement;
    }
    return uniqueSelector(el);
  }

  function findRowContainer(el) {
    let node = el;
    let best = null;
    while (node && node.nodeType === 1 && node !== document.body) {
      const selector = reusableSelector(node);
      try {
        const matches = document.querySelectorAll(selector);
        if (matches.length >= 2 && matches.length <= 200 && isVisible(node)) {
          best = { element: node, selector: selector, count: matches.length };
          break;
        }
      } catch (e) {}
      node = node.parentElement;
    }
    return best;
  }

  function relativeSelector(root, el) {
    if (!root || !el || root === el) {
      return ":scope";
    }
    const segments = [];
    let node = el;
    while (node && node !== root && node.nodeType === 1) {
      let segment = stableSegment(node);
      const parent = node.parentElement;
      if (parent) {
        try {
          const peers = Array.from(parent.children).filter(function (child) {
            return child.matches(segment);
          });
          if (peers.length > 1) {
            segment = nthOfTypeSegment(node);
          }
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
    if (!el) {
      return false;
    }
    return (
      el.hasAttribute("disabled") ||
      el.getAttribute("aria-disabled") === "true" ||
      el.classList.contains("disabled") ||
      el.classList.contains("is-disabled")
    );
  }

  window.visualPickerState = {
    status: "selecting_data",
    mode: "data",
    selections: [],
    next_button: null,
    messages: [],
  };

  const overlay = document.createElement("div");
  overlay.id = "__visual_picker_overlay";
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
  overlay.style.userSelect = "none";

  const title = document.createElement("div");
  title.style.fontWeight = "700";
  title.style.fontSize = "14px";
  title.style.marginBottom = "8px";
  title.textContent = "Visual Scraper Picker";

  const instructions = document.createElement("div");
  instructions.style.marginBottom = "10px";
  instructions.textContent = "Click data fields on the page. Each click will ask for a column label.";

  const list = document.createElement("div");
  list.style.maxHeight = "160px";
  list.style.overflow = "auto";
  list.style.padding = "8px";
  list.style.background = "rgba(255,255,255,0.06)";
  list.style.borderRadius = "8px";
  list.style.marginBottom = "10px";

  const buttonRow = document.createElement("div");
  buttonRow.style.display = "flex";
  buttonRow.style.gap = "8px";

  function makeButton(label, bg) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = label;
    btn.style.flex = "1";
    btn.style.padding = "10px";
    btn.style.border = "0";
    btn.style.borderRadius = "8px";
    btn.style.cursor = "pointer";
    btn.style.fontWeight = "700";
    btn.style.background = bg;
    btn.style.color = "#fff";
    return btn;
  }

  const doneButton = makeButton("Done Selecting Data", "#2563eb");
  const skipNextButton = makeButton("No Pagination", "#475569");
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
    const items = [];
    if (state.selections.length) {
      items.push("<div style='margin-bottom:6px;font-weight:700'>Fields</div>");
      state.selections.forEach(function (item, index) {
        items.push(
          "<div style='margin-bottom:8px'><strong>" +
            (index + 1) +
            ". " +
            item.label.replace(/</g, "&lt;") +
            "</strong><br><span style='opacity:.85'>" +
            (item.sample_text || "").replace(/</g, "&lt;").slice(0, 120) +
            "</span></div>"
        );
      });
    } else {
      items.push("<div style='opacity:.8'>No fields selected yet.</div>");
    }

    if (state.next_button) {
      items.push(
        "<hr style='border-color:rgba(255,255,255,.12)'><div><strong>Next button:</strong><br><span style='opacity:.85'>" +
          state.next_button.selector.replace(/</g, "&lt;") +
          "</span></div>"
      );
    }
    list.innerHTML = items.join("");
  }

  function setMode(mode) {
    const state = window.visualPickerState;
    state.mode = mode;
    state.status = mode === "data" ? "selecting_data" : "awaiting_next";
    instructions.textContent =
      mode === "data"
        ? "Click data fields on the page. Each click will ask for a column label."
        : "Click the website's Next Page button or arrow. Use 'No Pagination' if scraping only one page.";
    doneButton.style.display = mode === "data" ? "block" : "none";
    skipNextButton.style.display = mode === "next" ? "block" : "none";
    updateList();
  }

  function finish(status) {
    window.visualPickerState.status = status;
    highlight.style.display = "none";
    instructions.textContent =
      status === "complete"
        ? "Selection complete. You can close this browser window."
        : "Selection cancelled.";
  }

  function promptLabel(defaultValue) {
    const label = window.prompt("Enter a column label for this field:", defaultValue || "");
    if (label === null) {
      return null;
    }
    return label.trim();
  }

  doneButton.addEventListener("click", function () {
    if (!window.visualPickerState.selections.length) {
      window.alert("Select at least one data field first.");
      return;
    }
    setMode("next");
  });

  skipNextButton.addEventListener("click", function () {
    window.visualPickerState.next_button = null;
    finish("complete");
    updateList();
  });

  cancelButton.addEventListener("click", function () {
    finish("cancelled");
  });

  buttonRow.appendChild(doneButton);
  buttonRow.appendChild(skipNextButton);
  buttonRow.appendChild(cancelButton);
  overlay.appendChild(title);
  overlay.appendChild(instructions);
  overlay.appendChild(list);
  overlay.appendChild(buttonRow);
  document.documentElement.appendChild(overlay);
  document.documentElement.appendChild(highlight);

  function updateHighlight(el) {
    if (!el || overlay.contains(el)) {
      highlight.style.display = "none";
      return;
    }
    const rect = el.getBoundingClientRect();
    highlight.style.display = "block";
    highlight.style.left = rect.left + "px";
    highlight.style.top = rect.top + "px";
    highlight.style.width = rect.width + "px";
    highlight.style.height = rect.height + "px";
  }

  document.addEventListener(
    "mousemove",
    function (event) {
      const target = event.target;
      if (overlay.contains(target)) {
        highlight.style.display = "none";
        return;
      }
      updateHighlight(target);
    },
    true
  );

  document.addEventListener(
    "click",
    function (event) {
      const state = window.visualPickerState;
      if (state.status === "complete" || state.status === "cancelled") {
        return;
      }
      const target = event.target;
      if (overlay.contains(target)) {
        return;
      }

      event.preventDefault();
      event.stopPropagation();

      if (!isVisible(target)) {
        return;
      }

      if (state.mode === "data") {
        const defaultLabel = "Field " + (state.selections.length + 1);
        const label = promptLabel(defaultLabel);
        if (!label) {
          return;
        }
        const rowInfo = findRowContainer(target);
        state.selections.push({
          label: label,
          selector: uniqueSelector(target),
          reusable_selector: reusableSelector(target),
          row_selector: rowInfo ? rowInfo.selector : "",
          relative_selector: rowInfo ? relativeSelector(rowInfo.element, target) : "",
          sample_text: textFor(target),
        });
        updateList();
        return;
      }

      const selector = reusableSelector(target) || uniqueSelector(target);
      state.next_button = {
        selector: selector,
        unique_selector: uniqueSelector(target),
        disabled: isDisabledLike(target),
        sample_text: textFor(target),
      };
      updateList();
      finish("complete");
    },
    true
  );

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
        const selector = arguments[0];
        const nodes = Array.from(document.querySelectorAll(selector));
        return nodes
            .map(node => (node.innerText || node.textContent || '').replace(/\\s+/g, ' ').trim())
            .filter(Boolean);
    """
    try:
        return driver.execute_script(script, selector) or []
    except JavascriptException:
        return []


def normalize_rows(rows: List[Dict[str, str]], headers: List[str]) -> List[Dict[str, str]]:
    normalized = []
    for row in rows:
        normalized.append({header: row.get(header, "") for header in headers})
    return normalized


def slugify_filename_part(value: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower())
    return normalized.strip("_") or "rapor"


def first_matching_key(row: Dict[str, str], keywords: List[str]) -> Optional[str]:
    lowered = {key.lower(): key for key in row.keys()}
    for lower_key, original_key in lowered.items():
        if any(keyword in lower_key for keyword in keywords):
            return original_key
    return None


def flatten_scraped_texts(rows: List[Dict[str, str]]) -> List[str]:
    values: List[str] = []
    for row in rows:
        for value in row.values():
            text = " ".join((value or "").split()).strip()
            if text:
                values.append(text)
    return values


def extract_product_name(text: str) -> str:
    product = re.sub(r"^Karşılaştır\s+", "", text, flags=re.I)
    product = re.sub(r"\s+(Standart|Günlük)\s+Vadeli\s+Hesap.*$", "", product, flags=re.I)
    product = re.sub(r"\s+%\d+(?:,\d+)?\s+(Faiz|Kar Payı)\s+Oranı.*$", "", product, flags=re.I)
    return product.strip()


def infer_bank_name(product_name: str) -> str:
    return BANK_BY_PRODUCT.get(product_name, "")


def build_final_report_rows(rows: List[Dict[str, str]], report_time: str) -> List[Dict[str, str]]:
    if not rows:
        return []

    sample_row = rows[0]
    banka_key = first_matching_key(sample_row, ["banka"])
    urun_key = first_matching_key(sample_row, ["ürün", "urun", "product"])
    faiz_key = first_matching_key(sample_row, ["faiz", "oran", "rate"])

    final_rows: List[Dict[str, str]] = []
    if urun_key and faiz_key:
        for row in rows:
            product_name = (row.get(urun_key) or "").strip()
            rate = (row.get(faiz_key) or "").strip()
            bank_name = (row.get(banka_key) or "").strip() if banka_key else infer_bank_name(product_name)
            if product_name or rate or bank_name:
                final_rows.append(
                    {
                        "Rapor Tarihi": report_time,
                        "Banka Adı": bank_name,
                        "Ürün Adı": product_name,
                        "Faiz Oranı": rate,
                    }
                )
        return final_rows

    seen = set()
    for text in flatten_scraped_texts(rows):
        if text in seen:
            continue
        seen.add(text)
        rate_match = PRODUCT_RATE_PATTERN.search(text)
        if not rate_match:
            continue
        product_name = extract_product_name(text)
        if not product_name:
            continue
        final_rows.append(
            {
                "Rapor Tarihi": report_time,
                "Banka Adı": infer_bank_name(product_name),
                "Ürün Adı": product_name,
                "Faiz Oranı": "%" + rate_match.group("rate"),
            }
        )
    return final_rows


def write_final_report_file(rows: List[Dict[str, str]], output_dir: Path, report_time: str) -> Optional[Path]:
    final_rows = build_final_report_rows(rows, report_time)
    if not final_rows:
        return None

    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"nihai_faiz_raporu_{slugify_filename_part(timestamp)}.csv"
    output_path = output_dir / filename
    with output_path.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=FINAL_REPORT_HEADERS)
        writer.writeheader()
        writer.writerows(normalize_rows(final_rows, FINAL_REPORT_HEADERS))
    return output_path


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
    WebDriverWait(driver, 15).until(
        lambda d: len(d.find_elements(By.CSS_SELECTOR, row_selector)) > 0
    )
    row_elements = driver.find_elements(By.CSS_SELECTOR, row_selector)
    log(f"Detected {len(row_elements)} row containers.")

    for row_element in row_elements:
        row_data: Dict[str, str] = {}
        for field in fields:
            text_value = ""
            try:
                if field.relative_selector and field.row_selector == row_selector:
                    matches = row_element.find_elements(By.CSS_SELECTOR, field.relative_selector)
                else:
                    matches = row_element.find_elements(By.CSS_SELECTOR, field.reusable_selector)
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
            field.label: columns.get(field.label, [])[index]
            if index < len(columns.get(field.label, []))
            else ""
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


def wait_for_page_change(
    driver: webdriver.Chrome, previous_url: str, previous_signature: str, timeout: int = 15
) -> None:
    def changed(drv: webdriver.Chrome) -> bool:
        try:
            current_url = drv.current_url
            current_signature = drv.execute_script(
                "return document.body ? document.body.innerText.slice(0, 1500) : '';"
            )
            return current_url != previous_url or current_signature != previous_signature
        except WebDriverException:
            return False

    WebDriverWait(driver, timeout).until(changed)
    wait_for_page_ready(driver, timeout=timeout)


def write_csv_file(headers: List[str], rows: List[Dict[str, str]], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    filename = f"scraped_data_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    output_path = output_dir / filename
    with output_path.open("w", newline="", encoding="utf-8-sig") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=headers)
        writer.writeheader()
        writer.writerows(normalize_rows(rows, headers))
    return output_path


def run_scraping_job(config: Dict, log: Callable[[str], None]) -> Dict[str, Optional[Path]]:
    fields = [SelectionField(**item) for item in config["fields"]]
    next_selector = config.get("next_selector") or ""
    row_selector = determine_base_row_selector(fields)
    max_pages = int(config["max_pages"])
    target_url = config["url"]
    output_dir = Path(config["output_dir"])

    driver = None
    all_rows: List[Dict[str, str]] = []

    try:
        log("Launching headless browser for scheduled scrape.")
        driver = build_driver(headless=True)
        driver.get(target_url)
        wait_for_page_ready(driver)

        for page_number in range(1, max_pages + 1):
            log(f"Scraping page {page_number}/{max_pages}...")
            WebDriverWait(driver, 15).until(
                lambda d: d.execute_script("return document.readyState") == "complete"
            )

            page_rows: List[Dict[str, str]]
            if row_selector:
                try:
                    page_rows = scrape_using_rows(driver, fields, row_selector, log)
                except TimeoutException:
                    log("Row container selector did not resolve on this page. Falling back to global alignment.")
                    page_rows = scrape_using_global_alignment(driver, fields, log)
            else:
                page_rows = scrape_using_global_alignment(driver, fields, log)

            if page_rows:
                all_rows.extend(page_rows)
                log(f"Added {len(page_rows)} rows from page {page_number}.")
            else:
                log(f"No rows detected on page {page_number}.")

            if not next_selector or page_number >= max_pages:
                break

            next_button = find_clickable_next(driver, next_selector)
            if not next_button:
                log("Next page button not found or no longer clickable. Stopping pagination.")
                break

            previous_url = driver.current_url
            previous_signature = driver.execute_script(
                "return document.body ? document.body.innerText.slice(0, 1500) : '';"
            )
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", next_button)
            try:
                WebDriverWait(driver, 10).until(EC.element_to_be_clickable(next_button))
                next_button.click()
            except (ElementClickInterceptedException, TimeoutException, StaleElementReferenceException):
                driver.execute_script("arguments[0].click();", next_button)

            wait_for_page_change(driver, previous_url, previous_signature)
            time.sleep(1)

        if not all_rows:
            raise RuntimeError("No data was scraped. Check your selectors or the target page layout.")

        headers = [field.label for field in fields]
        report_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        raw_output_path = write_csv_file(headers, all_rows, output_dir)
        final_output_path = write_final_report_file(all_rows, output_dir, report_time)
        log(f"Ham CSV kaydedildi: {raw_output_path}")
        if final_output_path:
            log(f"Nihai rapor kaydedildi: {final_output_path}")
        else:
            log("Nihai rapor oluşturulamadı. Ham veri rapor formatına dönüştürülemedi.")
        return {"raw_csv": raw_output_path, "final_csv": final_output_path}
    finally:
        if driver:
            driver.quit()


class ScraperApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Advanced Visual Web Scraper")
        self.root.geometry("840x620")

        self.selected_fields: List[Dict] = []
        self.next_selector: str = ""
        self.scheduler_thread: Optional[threading.Thread] = None
        self.scheduler_running = False
        self.job_running = False

        self.url_var = tk.StringVar()
        self.time_var = tk.StringVar(value="09:00")
        self.max_pages_var = tk.StringVar(value="5")
        self.output_dir_var = tk.StringVar(value=str(Path.cwd() / "scraper_output"))

        self._build_ui()

    def _build_ui(self) -> None:
        main = ttk.Frame(self.root, padding=16)
        main.pack(fill="both", expand=True)

        form = ttk.LabelFrame(main, text="Configuration", padding=12)
        form.pack(fill="x")

        ttk.Label(form, text="Target URL").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(form, textvariable=self.url_var, width=80).grid(row=0, column=1, sticky="ew", pady=4)

        ttk.Label(form, text="Scraping Time (HH:MM)").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(form, textvariable=self.time_var, width=20).grid(row=1, column=1, sticky="w", pady=4)

        ttk.Label(form, text="Max Pages to Scrape").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Entry(form, textvariable=self.max_pages_var, width=20).grid(row=2, column=1, sticky="w", pady=4)

        ttk.Label(form, text="Output Folder").grid(row=3, column=0, sticky="w", pady=4)
        ttk.Entry(form, textvariable=self.output_dir_var, width=80).grid(row=3, column=1, sticky="ew", pady=4)

        form.columnconfigure(1, weight=1)

        actions = ttk.Frame(main, padding=(0, 12))
        actions.pack(fill="x")
        ttk.Button(actions, text="Configure Visual Picker", command=self.configure_picker).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Run Once Now", command=self.run_once).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Start Service", command=self.start_service).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Stop Service", command=self.stop_service).pack(side="left")

        selection_frame = ttk.LabelFrame(main, text="Captured Selectors", padding=12)
        selection_frame.pack(fill="both", expand=False)

        self.selection_text = scrolledtext.ScrolledText(selection_frame, height=10, wrap="word")
        self.selection_text.pack(fill="both", expand=True)
        self.selection_text.insert("end", "No selectors captured yet.\n")
        self.selection_text.configure(state="disabled")

        log_frame = ttk.LabelFrame(main, text="Service Log", padding=12)
        log_frame.pack(fill="both", expand=True, pady=(12, 0))

        self.log_text = scrolledtext.ScrolledText(log_frame, height=14, wrap="word")
        self.log_text.pack(fill="both", expand=True)
        self.log("Application ready.")

    def log(self, message: str) -> None:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{timestamp}] {message}\n"
        self.root.after(0, self._append_log, line)

    def _append_log(self, line: str) -> None:
        self.log_text.insert("end", line)
        self.log_text.see("end")

    def update_selection_view(self) -> None:
        def render() -> None:
            self.selection_text.configure(state="normal")
            self.selection_text.delete("1.0", "end")
            if not self.selected_fields:
                self.selection_text.insert("end", "No selectors captured yet.\n")
            else:
                for index, field in enumerate(self.selected_fields, start=1):
                    self.selection_text.insert(
                        "end",
                        f"{index}. {field['label']}\n"
                        f"   Selector: {field['selector']}\n"
                        f"   Reusable: {field['reusable_selector']}\n"
                        f"   Row Selector: {field['row_selector'] or '-'}\n"
                        f"   Relative Selector: {field['relative_selector'] or '-'}\n"
                        f"   Sample: {field['sample_text']}\n\n",
                    )
                self.selection_text.insert(
                    "end",
                    f"Next Page Selector: {self.next_selector or 'Not configured (single page mode)'}\n",
                )
            self.selection_text.configure(state="disabled")

        self.root.after(0, render)

    def validate_inputs(self, require_picker: bool = True) -> bool:
        url = self.url_var.get().strip()
        time_text = self.time_var.get().strip()
        max_pages_text = self.max_pages_var.get().strip()

        if not url:
            messagebox.showerror("Missing URL", "Please enter the target URL.")
            return False

        try:
            datetime.strptime(time_text, "%H:%M")
        except ValueError:
            messagebox.showerror("Invalid Time", "Scraping Time must be in HH:MM format.")
            return False

        try:
            max_pages = int(max_pages_text)
            if max_pages < 1:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid Max Pages", "Max Pages to Scrape must be a positive integer.")
            return False

        if require_picker and not self.selected_fields:
            messagebox.showerror("No Selectors", "Configure the visual picker before starting the service.")
            return False

        return True

    def configure_picker(self) -> None:
        if not self.validate_inputs(require_picker=False):
            return

        url = self.url_var.get().strip()
        self.log("Opening browser for interactive selector capture.")
        driver = None
        try:
            driver = build_driver(headless=False)
            driver.get(url)
            wait_for_page_ready(driver)
            driver.execute_script(PICKER_SCRIPT)
            messagebox.showinfo(
                "Picker Instructions",
                "In the browser:\n"
                "1. Click each data field and assign a label.\n"
                "2. Click 'Done Selecting Data'.\n"
                "3. Click the website's Next button, or choose 'No Pagination'.",
            )

            state = self._poll_picker_state(driver)
            if not state or state.get("status") == "cancelled":
                self.log("Visual picker cancelled.")
                return

            selections = state.get("selections") or []
            if not selections:
                messagebox.showerror("No Data Fields", "No fields were captured from the picker.")
                return

            self.selected_fields = selections
            next_button = state.get("next_button")
            self.next_selector = next_button.get("selector", "") if next_button else ""
            self.update_selection_view()
            self.log(
                f"Captured {len(self.selected_fields)} data selectors and "
                f"{'a pagination selector' if self.next_selector else 'no pagination selector'}."
            )
        except Exception as exc:
            self.log(f"Picker setup failed: {exc}")
            messagebox.showerror("Picker Error", str(exc))
        finally:
            if driver:
                driver.quit()

    def _poll_picker_state(self, driver: webdriver.Chrome, timeout: int = 1800) -> Optional[Dict]:
        start = time.time()
        while time.time() - start < timeout:
            try:
                state = driver.execute_script("return window.visualPickerState || null;")
            except WebDriverException:
                raise RuntimeError("Browser window was closed before selection completed.")

            if state and state.get("status") in {"complete", "cancelled"}:
                return state
            time.sleep(0.5)
        raise TimeoutError("Timed out waiting for selector capture to finish.")

    def current_config(self) -> Dict:
        return {
            "url": self.url_var.get().strip(),
            "time": self.time_var.get().strip(),
            "max_pages": int(self.max_pages_var.get().strip()),
            "output_dir": self.output_dir_var.get().strip(),
            "fields": self.selected_fields,
            "next_selector": self.next_selector,
        }

    def run_once(self) -> None:
        if not self.validate_inputs(require_picker=True):
            return
        if self.job_running:
            self.log("A scrape job is already running.")
            return
        self._launch_job_thread(self.current_config())

    def start_service(self) -> None:
        if not self.validate_inputs(require_picker=True):
            return
        if self.scheduler_running:
            self.log("Scheduler is already running.")
            return

        schedule.clear("visual_scraper")
        config = self.current_config()
        schedule.every().day.at(config["time"]).do(self._scheduled_job).tag("visual_scraper")
        self.scheduler_running = True
        self.scheduler_thread = threading.Thread(target=self._scheduler_loop, daemon=True)
        self.scheduler_thread.start()
        self.log(f"Service started. Daily scrape scheduled at {config['time']}.")

    def stop_service(self) -> None:
        self.scheduler_running = False
        schedule.clear("visual_scraper")
        self.log("Service stopped.")

    def _scheduler_loop(self) -> None:
        while self.scheduler_running:
            schedule.run_pending()
            time.sleep(1)

    def _scheduled_job(self):
        self.log("Scheduled trigger received.")
        self._launch_job_thread(self.current_config())

    def _launch_job_thread(self, config: Dict) -> None:
        worker = threading.Thread(target=self._run_job, args=(config,), daemon=True)
        worker.start()

    def _run_job(self, config: Dict) -> None:
        if self.job_running:
            self.log("Skipped run because another scrape job is still in progress.")
            return

        self.job_running = True
        try:
            outputs = run_scraping_job(config, self.log)
            if outputs.get("final_csv"):
                self.log(f"İşlem tamamlandı. Nihai rapor: {outputs['final_csv']}")
            elif outputs.get("raw_csv"):
                self.log(f"İşlem tamamlandı. Ham CSV: {outputs['raw_csv']}")
        except Exception as exc:
            self.log(f"Scrape failed: {exc}")
        finally:
            self.job_running = False


def main() -> None:
    root = tk.Tk()
    ttk.Style().theme_use("clam")
    app = ScraperApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
