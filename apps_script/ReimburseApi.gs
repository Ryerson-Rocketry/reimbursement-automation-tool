/**
 * Reimbursement tool web API. Lives in the same Apps Script project as the
 * Discord reminder bot ("Finance Updates Bot"), as its own file.
 *
 * Every global here starts with API_ / api or ends in "_" so nothing clashes
 * with the bot's code, and helpers stay out of the editor's Run menu.
 * The only public entry point is doPost (one per project).
 *
 * Deploy: Web app, Execute as: Me, Who has access: Anyone.
 * Update by editing the EXISTING deployment (keeps the same URL).
 *
 * Script Properties (Project Settings -> Script Properties):
 *   API_KEY             shared secret, also in config.json
 *   TEMPLATE_ID         Drive file ID of the summary template sheet
 *   SUMMARY_FOLDER_ID   Drive folder ID where new summaries go
 *   BOOKS_SHEET         (optional) tab name; default = newest "Books YY-YY" tab
 */

const API_HEADER_ROW = 2;          // headers on row 2, data from row 3
const API_FIRST_DATA_ROW = 3;

// Team Books columns are found by header text (like the Discord bot does),
// so inserting or moving columns doesn't break anything.
const API_HEADERS = {
  purchase_date: "Purchased",
  added:         "Added",
  req_no:        "Req# in Drive",
  reimb_no:      "REIMB #",
  item:          "Item",
  requested_by:  "Req. By",
  buyer:         "Payer",
  category:      "Category",
  type:          "Type",
  status:        "Status",
  paid_in:       "Paid In",
  amount:        "Amount",
  credit:        "Credit",   // running-total formula, never given a value
};
const API_STATUS_NEW = "Not Submitted";
const API_STATUS_SUBMITTED = "In-progress";

// Summary template ("Cheque Requisition Expense Summary Table") layout.
const API_SUM_FIRST_ROW = 2;        // first item row
const API_SUM_TEMPLATE_ROWS = 22;   // item rows 2..23, "Total" row is 24
const API_SUM_LAST_COL = 9;         // A..I kept; J onward (notes) deleted

function doPost(e) {
  const props = PropertiesService.getScriptProperties();
  let data;
  try { data = JSON.parse(e.postData.contents); }
  catch (err) { return apiReply_({ ok: false, error: "bad json" }); }
  if (!data.key || data.key !== props.getProperty("API_KEY")) {
    return apiReply_({ ok: false, error: "unauthorized" });
  }

  const handlers = {
    options: apiOptions_,
    append_items: apiAppendItems_,
    create_summary: apiCreateSummary_,
    export_xlsx: apiExportXlsx_,
    mark_submitted: apiMarkSubmitted_,
  };
  const fn = handlers[data.action];
  if (!fn) return apiReply_({ ok: false, error: "unknown action" });

  // Shared with the Discord bot's weekly check, which can hold it a while.
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(30000)) {
    return apiReply_({ ok: false, error: "sheet busy (reminder bot running?), try again in a minute" });
  }
  try {
    return apiReply_(Object.assign({ ok: true }, fn(data, props)));
  } catch (err) {
    return apiReply_({ ok: false, error: String(err && err.message || err) });
  } finally {
    lock.releaseLock();
  }
}

// ---- actions ---------------------------------------------------------------

/** Dropdown values for Category / Type / Paid In, read from data validation. */
function apiOptions_(data, props) {
  const sh = apiBooks_(props), col = apiCols_(sh), r = API_FIRST_DATA_ROW;
  return {
    sheet: sh.getName(),
    categories: apiValidationList_(sh.getRange(r, col.category)),
    types: apiValidationList_(sh.getRange(r, col.type)),
    currencies: apiValidationList_(sh.getRange(r, col.paid_in)),
  };
}

/**
 * Write items after the last used row (judged by the Item column), all with
 * the next Req# and status "Not Submitted". Returns the rows and the Req#.
 */
function apiAppendItems_(data, props) {
  const sh = apiBooks_(props), col = apiCols_(sh);
  const items = data.items || [];
  if (!items.length || items.length > 50) throw new Error("expected 1-50 items");

  const last = apiLastRowIn_(sh, col.item);
  const reqNo = apiNextReqNo_(sh, col, last, props);
  const added = apiParseDate_(data.added);
  const first = last + 1, n = items.length;

  const values = {   // field -> one value per item
    purchase_date: [], added: [], req_no: [], item: [], requested_by: [],
    buyer: [], category: [], type: [], status: [], paid_in: [], amount: [],
  };
  items.forEach(it => {
    const amount = Number(it.amount);
    if (!it.item || !isFinite(amount)) throw new Error("bad item: " + JSON.stringify(it));
    values.purchase_date.push(apiParseDate_(it.purchase_date));
    values.added.push(added);
    values.req_no.push(reqNo);
    values.item.push(String(it.item));
    values.requested_by.push(String(it.requested_by || ""));
    values.buyer.push(String(it.buyer || ""));
    values.category.push(String(it.category || ""));
    values.type.push(String(it.type || ""));
    values.status.push(API_STATUS_NEW);
    values.paid_in.push(String(it.paid_in || "CAD"));
    values.amount.push(amount);
  });

  for (let row = first; row < first + n; row++) apiPrepareRow_(sh, col, row);
  // One write per column; Credit and REIMB # are left alone.
  Object.keys(values).forEach(f => {
    sh.getRange(first, col[f], n, 1).setValues(values[f].map(v => [v]));
  });
  const rows = [];
  for (let i = 0; i < n; i++) rows.push(first + i);
  return { rows: rows, req_no: reqNo };
}

/**
 * Copy the template into the summary folder as "### - Name - Items", fill one
 * row per item, and delete the unused rows and the note columns.
 */
function apiCreateSummary_(data, props) {
  const items = data.items || [];
  if (!items.length || items.length > 50) throw new Error("expected 1-50 items");
  const name = String(data.name || "").trim();
  if (!/^\d{3,} - /.test(name)) throw new Error("bad summary name: " + name);

  const tpl = DriveApp.getFileById(props.getProperty("TEMPLATE_ID"));
  const folder = DriveApp.getFolderById(props.getProperty("SUMMARY_FOLDER_ID"));
  const copy = tpl.makeCopy(name, folder);
  const sh = SpreadsheetApp.openById(copy.getId()).getSheets()[0];

  if (sh.getMaxColumns() > API_SUM_LAST_COL) {
    sh.deleteColumns(API_SUM_LAST_COL + 1, sh.getMaxColumns() - API_SUM_LAST_COL);
  }
  // More items than template rows: insert inside the SUM ranges so they grow.
  const extra = items.length - API_SUM_TEMPLATE_ROWS;
  if (extra > 0) sh.insertRowsAfter(API_SUM_FIRST_ROW + API_SUM_TEMPLATE_ROWS - 2, extra);

  const rows = items.map((it, i) => {
    const before = Number(it.before_tax), tax = Number(it.tax || 0);
    if (!isFinite(before) || !isFinite(tax)) throw new Error("bad amount: " + JSON.stringify(it));
    return [i + 1, String(it.vendor || ""), String(it.invoice_no || ""),
            apiParseDate_(it.purchase_date), String(it.account_code || ""),
            String(it.activity_code || ""), apiRound2_(before), apiRound2_(tax)];
  });
  sh.getRange(API_SUM_FIRST_ROW, 1, rows.length, 8).setValues(rows);
  sh.getRange(API_SUM_FIRST_ROW, 4, rows.length, 1).setNumberFormat("dd/mm/yyyy");
  sh.getRange(API_SUM_FIRST_ROW, 9, rows.length, 1).setFormulaR1C1("=SUM(R[0]C[-2]+R[0]C[-1])");
  // Delete unused rows between the last item and "Total" (SUM ranges shrink).
  if (rows.length < API_SUM_TEMPLATE_ROWS) {
    sh.deleteRows(API_SUM_FIRST_ROW + rows.length, API_SUM_TEMPLATE_ROWS - rows.length);
  }
  SpreadsheetApp.flush();
  return { id: copy.getId(), url: copy.getUrl(), name: name };
}

/** Return a summary sheet as base64 .xlsx (for the Jira "excel summary"). */
function apiExportXlsx_(data, props) {
  const id = String(data.file_id || "");
  if (!/^[\w-]{20,}$/.test(id)) throw new Error("bad file id");
  // Only allow exporting files that live in the summary folder.
  const folderId = props.getProperty("SUMMARY_FOLDER_ID");
  const parents = DriveApp.getFileById(id).getParents();
  let inFolder = false;
  while (parents.hasNext()) if (parents.next().getId() === folderId) inFolder = true;
  if (!inFolder) throw new Error("file is not in the summary folder");

  SpreadsheetApp.flush();
  const resp = UrlFetchApp.fetch(
    "https://docs.google.com/spreadsheets/d/" + id + "/export?format=xlsx",
    { headers: { Authorization: "Bearer " + ScriptApp.getOAuthToken() } });
  return { data: Utilities.base64Encode(resp.getBlob().getBytes()) };
}

/** After Jira submission: Status -> In-progress, fill REIMB #. */
function apiMarkSubmitted_(data, props) {
  const sh = apiBooks_(props), col = apiCols_(sh);
  const rows = data.rows || [], names = data.items || [];
  if (!rows.length || rows.length !== names.length) throw new Error("rows/items mismatch");
  const reimb = String(data.reimb_no || "");
  if (!/^[A-Z][A-Z0-9]*-\d+$/.test(reimb)) throw new Error("bad REIMB #: " + reimb);
  rows.forEach((r, i) => {   // refuse if someone moved rows in the meantime
    if (String(sh.getRange(r, col.item).getValue()) !== String(names[i])) {
      throw new Error("row " + r + " no longer holds '" + names[i] + "'");
    }
  });
  rows.forEach(r => {
    sh.getRange(r, col.reimb_no).setValue(reimb);
    sh.getRange(r, col.status).setValue(API_STATUS_SUBMITTED);
  });
  return {};
}

// ---- helpers ---------------------------------------------------------------

/** BOOKS_SHEET property if set, else the newest "Books YY-YY" tab. */
function apiBooks_(props) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const name = props.getProperty("BOOKS_SHEET");
  if (name) {
    const sh = ss.getSheetByName(name);
    if (!sh) throw new Error("tab '" + name + "' not found");
    return sh;
  }
  const tabs = ss.getSheets().filter(s => /^Books \d{2}-\d{2}$/.test(s.getName()));
  if (!tabs.length) throw new Error("no 'Books YY-YY' tab found");
  tabs.sort((a, b) => a.getName() < b.getName() ? 1 : -1);
  return tabs[0];
}

/** {field: 1-based column} from the header row; errors name missing headers. */
function apiCols_(sh) {
  const norm = v => String(v || "").trim().toLowerCase().replace(/\s+/g, " ");
  const headers = sh.getRange(API_HEADER_ROW, 1, 1, sh.getLastColumn())
    .getDisplayValues()[0].map(norm);
  const col = {}, missing = [];
  Object.keys(API_HEADERS).forEach(f => {
    const i = headers.indexOf(norm(API_HEADERS[f]));
    if (i < 0) missing.push(API_HEADERS[f]); else col[f] = i + 1;
  });
  if (missing.length) throw new Error("missing column header(s): " + missing.join(", "));
  return col;
}

/**
 * Next Req# in Drive: one more than the highest number in the Req# column OR
 * at the start of a file name in the summary folder ("013 - Name - Items"),
 * so a summary someone started but never finished still reserves its number.
 */
function apiNextReqNo_(sh, col, last, props) {
  let max = 0;
  if (last >= API_FIRST_DATA_ROW) {
    sh.getRange(API_FIRST_DATA_ROW, col.req_no, last - API_FIRST_DATA_ROW + 1, 1).getValues()
      .forEach(r => { const n = Number(r[0]); if (isFinite(n) && n > max) max = n; });
  }
  const files = DriveApp.getFolderById(props.getProperty("SUMMARY_FOLDER_ID")).getFiles();
  while (files.hasNext()) {
    const m = /^\s*(\d+)\s*-/.exec(files.next().getName());
    if (m && Number(m[1]) > max) max = Number(m[1]);
  }
  return max + 1;
}

/**
 * Rows are pre-formatted (Credit formula + dropdowns) to about row 128.
 * Past that, copy formatting, validation and the Credit formula from above.
 */
function apiPrepareRow_(sh, col, row) {
  if (row > sh.getMaxRows()) sh.insertRowsAfter(sh.getMaxRows(), row - sh.getMaxRows());
  const credit = sh.getRange(row, col.credit);
  if (credit.getFormula()) return;
  const width = sh.getLastColumn();
  const above = sh.getRange(row - 1, 1, 1, width), target = sh.getRange(row, 1, 1, width);
  above.copyTo(target, SpreadsheetApp.CopyPasteType.PASTE_FORMAT, false);
  above.copyTo(target, SpreadsheetApp.CopyPasteType.PASTE_DATA_VALIDATION, false);
  // Same formula as the rows above: =IF(ISBLANK(M5), , N4+M5)
  credit.setFormulaR1C1("=IF(ISBLANK(R[0]C[" + (col.amount - col.credit) + "]), , " +
                        "R[-1]C+R[0]C[" + (col.amount - col.credit) + "])");
}

function apiValidationList_(range) {
  const rule = range.getDataValidation();
  if (!rule) return [];
  const t = rule.getCriteriaType(), v = rule.getCriteriaValues();
  if (t === SpreadsheetApp.DataValidationCriteria.VALUE_IN_LIST) return v[0];
  if (t === SpreadsheetApp.DataValidationCriteria.VALUE_IN_RANGE) {
    return v[0].getValues().flat().filter(String);
  }
  return [];
}

function apiLastRowIn_(sh, colNum) {
  const vals = sh.getRange(1, colNum, sh.getMaxRows(), 1).getValues();
  for (let i = vals.length - 1; i >= API_FIRST_DATA_ROW - 1; i--) {
    if (vals[i][0] !== "") return i + 1;
  }
  return API_HEADER_ROW;
}

function apiParseDate_(s) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || ""));
  if (!m) throw new Error("bad date: " + s);
  return new Date(+m[1], +m[2] - 1, +m[3]);
}

function apiRound2_(n) { return Math.round(n * 100) / 100; }

function apiReply_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}
