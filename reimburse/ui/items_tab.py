"""Tab 2: the items in this reimbursement (one Team Books row each)."""

import tkinter as tk
import tkinter.font as tkfont
from datetime import date
from tkinter import messagebox, ttk

from tkcalendar import DateEntry

from ..codes import ACCOUNT_CODES, ACTIVITY_CODE, account_label, code_from_label
from ..models import Item, total
from .widgets import PAD, FilterCombobox

COLUMNS = [  # (id, heading, sample text that must fit, anchor)
    ("date", "Purchased", "2026-12-31", "w"),
    ("item", "Item", "Aluminum bulkhead stock", "w"),
    ("vendor", "Vendor", "Metal Supermarkets", "w"),
    ("category", "Category", "Control Systems", "w"),
    ("before", "Before tax", "Before tax", "e"),
    ("tax", "Tax", "1,000.00", "e"),
    ("total", "Total", "10,000.00", "e"),
    ("account", "Account", "Account", "w"),
]


def parse_money(s: str) -> float:
    s = s.strip().replace("$", "").replace(",", "")
    if not s:
        return 0.0
    v = float(s)          # ValueError for junk
    if v < 0:
        raise ValueError("negative")
    return round(v, 2)


class ItemsTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=12)
        self.app = app
        self.items: list[Item] = []
        self.editing: int | None = None   # index of the item loaded in the form

        # ---- list -----------------------------------------------------------
        top = ttk.Frame(self)
        top.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(top, columns=[c[0] for c in COLUMNS],
                                 show="headings", height=7, selectmode="browse")
        font = tkfont.nametofont("TkDefaultFont")
        for cid, head, sample, anchor in COLUMNS:
            self.tree.heading(cid, text=head)
            width = font.measure(sample) + 16
            stretch = cid in ("item", "vendor")   # these share the leftover space
            self.tree.column(cid, width=width // 2 if stretch else width,
                             minwidth=40 if stretch else width,
                             anchor=anchor, stretch=stretch)
        sb = ttk.Scrollbar(top, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda _: self._load_selected())

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(PAD, 0))
        self.total_lbl = ttk.Label(bar, text="", font=("TkDefaultFont", 10, "bold"))
        self.total_lbl.pack(side="left")
        ttk.Button(bar, text="Remove selected", command=self._remove).pack(side="right")
        ttk.Button(bar, text="Move down", command=lambda: self._move(1)).pack(side="right", padx=PAD)
        ttk.Button(bar, text="Move up", command=lambda: self._move(-1)).pack(side="right")

        # ---- editor ---------------------------------------------------------
        form = ttk.LabelFrame(self, text="Item details", padding=PAD)
        form.pack(fill="x", pady=(PAD, 0))
        for c in (1, 3):
            form.columnconfigure(c, weight=1)
        self.v = {k: tk.StringVar() for k in (
            "item", "vendor", "invoice_no", "requested_by", "buyer", "category",
            "type", "paid_in", "before_tax", "tax", "account")}

        def put(r, c, label, w):
            ttk.Label(form, text=label).grid(row=r, column=c * 2, sticky="w", padx=PAD, pady=3)
            w.grid(row=r, column=c * 2 + 1, sticky="ew", padx=PAD, pady=3)
            return w

        put(0, 0, "Item description", ttk.Entry(form, textvariable=self.v["item"]))
        self.date = put(0, 1, "Purchase date", DateEntry(form, date_pattern="yyyy-mm-dd",
                                                         maxdate=date.today()))
        put(1, 0, "Vendor / store", ttk.Entry(form, textvariable=self.v["vendor"]))
        put(1, 1, "Receipt / invoice #", ttk.Entry(form, textvariable=self.v["invoice_no"]))
        put(2, 0, "Requested by", ttk.Entry(form, textvariable=self.v["requested_by"]))
        put(2, 1, "Payer (who paid)", ttk.Entry(form, textvariable=self.v["buyer"]))
        self.cat_cb = put(3, 0, "Category (subteam)", ttk.Combobox(
            form, textvariable=self.v["category"], state="readonly"))
        self.type_cb = put(3, 1, "Type", ttk.Combobox(
            form, textvariable=self.v["type"], state="readonly"))
        self.cur_cb = put(4, 0, "Paid in", ttk.Combobox(
            form, textvariable=self.v["paid_in"], state="readonly", width=8))
        self.acct_cb = put(4, 1, "Account code", FilterCombobox(
            form, [account_label(c) for c, _, _ in ACCOUNT_CODES], textvariable=self.v["account"]))
        put(5, 0, "Before tax ($)", ttk.Entry(form, textvariable=self.v["before_tax"]))
        put(5, 1, "Tax ($)", ttk.Entry(form, textvariable=self.v["tax"]))
        self.item_total = ttk.Label(form, text="Total: $0.00")
        self.item_total.grid(row=6, column=3, sticky="e", padx=PAD)
        ttk.Label(form, text=f"Activity code {ACTIVITY_CODE} (MetRocketry) is added automatically.",
                  foreground="gray").grid(row=6, column=0, columnspan=3, sticky="w", padx=PAD)
        for k in ("before_tax", "tax"):
            self.v[k].trace_add("write", lambda *_: self._update_item_total())

        btns = ttk.Frame(form)
        btns.grid(row=7, column=0, columnspan=4, sticky="e", pady=(PAD, 0))
        self.save_btn = ttk.Button(btns, text="Add item", command=self._save_item)
        self.save_btn.pack(side="right")
        ttk.Button(btns, text="Clear / new item", command=self.clear_form).pack(side="right", padx=PAD)

        self.set_options(app.options)
        self.clear_form()

    # ---- options / defaults ------------------------------------------------

    def set_options(self, opts: dict) -> None:
        self.cat_cb["values"] = opts["categories"]
        self.type_cb["values"] = opts["types"]
        self.cur_cb["values"] = opts["currencies"]

    def _default_name(self) -> str:
        p = self.app.profile
        return p.preferred_name or p.first_name

    def clear_form(self):
        self.editing = None
        self.tree.selection_remove(self.tree.selection())
        for k in ("item", "vendor", "invoice_no", "category", "before_tax", "tax"):
            self.v[k].set("")
        self.v["requested_by"].set(self._default_name())
        self.v["buyer"].set(self._default_name())
        self.v["type"].set("Reimbursement")
        self.v["paid_in"].set("CAD")
        self.v["account"].set(account_label(self.app.profile.last_account_code))
        self.date.set_date(date.today())
        self.save_btn.config(text="Add item")

    def _update_item_total(self):
        try:
            t = parse_money(self.v["before_tax"].get()) + parse_money(self.v["tax"].get())
            self.item_total.config(text=f"Total: ${t:,.2f}", foreground="")
        except ValueError:
            self.item_total.config(text="Total: invalid amount", foreground="red")

    # ---- add / edit / remove ----------------------------------------------

    def _form_item(self) -> Item | None:
        g = {k: v.get().strip() for k, v in self.v.items()}
        problems = []
        if not g["item"]:
            problems.append("Item description is required.")
        if not g["vendor"]:
            problems.append("Vendor is required (for the summary sheet).")
        if not g["requested_by"] or not g["buyer"]:
            problems.append("Requested by and Payer are required.")
        if not g["category"]:
            problems.append("Pick a category.")
        if not g["type"]:
            problems.append("Pick a type.")
        if not self.acct_cb.valid():
            problems.append("Pick an account code from the list.")
        try:
            before, tax = parse_money(g["before_tax"]), parse_money(g["tax"])
            if before <= 0:
                problems.append("Before-tax amount must be more than 0.")
        except ValueError:
            problems.append("Amounts must be numbers, e.g. 12.50.")
            before = tax = 0.0
        try:
            d = self.date.get_date()
        except ValueError:
            problems.append("Purchase date is not valid.")
            d = date.today()
        if problems:
            messagebox.showerror("Item", "\n".join(problems), parent=self)
            return None
        return Item(purchase_date=d, item=g["item"], requested_by=g["requested_by"],
                    buyer=g["buyer"], category=g["category"], type=g["type"],
                    before_tax=before, tax=tax, paid_in=g["paid_in"] or "CAD",
                    vendor=g["vendor"], invoice_no=g["invoice_no"],
                    account_code=code_from_label(g["account"]), activity_code=ACTIVITY_CODE)

    def _save_item(self):
        it = self._form_item()
        if it is None:
            return
        if self.editing is None:
            self.items.append(it)
        else:
            self.items[self.editing] = it
        self.app.profile.last_account_code = it.account_code
        self.refresh()
        self.clear_form()

    def _load_selected(self):
        sel = self.tree.selection()
        if not sel:
            return
        i = int(sel[0])
        it = self.items[i]
        self.editing = i
        for k in ("item", "vendor", "invoice_no", "requested_by", "buyer",
                  "category", "type", "paid_in"):
            self.v[k].set(getattr(it, k))
        self.v["before_tax"].set(f"{it.before_tax:.2f}")
        self.v["tax"].set(f"{it.tax:.2f}")
        self.v["account"].set(account_label(it.account_code))
        self.date.set_date(it.purchase_date)
        self.save_btn.config(text="Update item")

    def _remove(self):
        sel = self.tree.selection()
        if sel:
            del self.items[int(sel[0])]
            self.refresh()
            self.clear_form()

    def _move(self, delta: int):
        sel = self.tree.selection()
        if not sel:
            return
        i = int(sel[0])
        j = i + delta
        if 0 <= j < len(self.items):
            self.items[i], self.items[j] = self.items[j], self.items[i]
            self.refresh()
            self.tree.selection_set(str(j))

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for i, it in enumerate(self.items):
            self.tree.insert("", "end", iid=str(i), values=(
                it.purchase_date.isoformat(), it.item, it.vendor, it.category,
                f"{it.before_tax:,.2f}", f"{it.tax:,.2f}", f"{it.amount:,.2f}",
                it.account_code))
        n = len(self.items)
        self.total_lbl.config(text=f"{n} item{'s' if n != 1 else ''}, total ${total(self.items):,.2f}")
        self.app.on_items_changed()

    def reset(self):
        self.items = []
        self.refresh()
        self.clear_form()
