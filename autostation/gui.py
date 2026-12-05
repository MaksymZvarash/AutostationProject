from __future__ import annotations

import tkinter as tk
from tkinter import ttk, messagebox
from tkinter.scrolledtext import ScrolledText
from pathlib import Path
from datetime import date
from typing import Any

from .db import Database
from .services import (
    AppError, ConflictError, DependencyError, NotFoundError,
    RouteService, ScheduleService, TicketService, TripService,
    ValidationError, format_stops_text, mask_to_weekdays, parse_stops_text,
)


class AutoStationApp(tk.Tk):

    BG = "#F3F6FA"
    NAVY = "#183153"
    BLUE = "#2463A6"
    TEXT = "#243247"
    MUTED = "#64748B"
    WHITE = "#FFFFFF"
    WEEKDAYS = [(1, "Пн"), (2, "Вт"), (3, "Ср"), (4, "Чт"), (5, "Пт"), (6, "Сб"), (7, "Нд")]

    def __init__(self, database: Database, db_path: Path):
        super().__init__()
        self.database = database
        self.db_path = db_path
        self.routes = RouteService(database)
        self.schedules = ScheduleService(database)
        self.trips = TripService(database)
        self.tickets = TicketService(database)

        self.title("АС «Автостанція»")
        self.geometry("1240x880")
        self.minsize(1040, 720)
        self.configure(bg=self.BG)
        self._configure_style()
        self._build_shell()
        self._build_routes_tab()
        self._build_schedules_tab()
        self._build_trips_tab()
        self._build_tickets_tab()
        self.refresh_all()

    def _configure_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=self.BG)
        style.configure("Card.TFrame", background=self.WHITE)
        style.configure("TLabel", background=self.BG, foreground=self.TEXT, font=("Segoe UI", 10))
        style.configure("Card.TLabel", background=self.WHITE, foreground=self.TEXT, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=self.WHITE, foreground=self.MUTED, font=("Segoe UI", 9))
        style.configure("Header.TLabel", background=self.NAVY, foreground=self.WHITE, font=("Segoe UI", 18, "bold"))
        style.configure("SubHeader.TLabel", background=self.NAVY, foreground="#D8E5F5", font=("Segoe UI", 9))
        style.configure("Section.TLabel", background=self.WHITE, foreground=self.NAVY, font=("Segoe UI", 12, "bold"))
        style.configure("TButton", font=("Segoe UI", 9), padding=(9, 6))
        style.configure("Accent.TButton", background=self.BLUE, foreground=self.WHITE, font=("Segoe UI", 9, "bold"))
        style.map("Accent.TButton", background=[("active", "#1C5088"), ("disabled", "#9BB5D0")])
        style.configure("Danger.TButton", foreground="#A32727")
        style.configure("TEntry", padding=6, fieldbackground=self.WHITE)
        style.configure("TCombobox", padding=6, fieldbackground=self.WHITE)
        style.configure("TNotebook", background=self.BG, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(16, 9), font=("Segoe UI", 10, "bold"))
        style.map("TNotebook.Tab", background=[("selected", self.WHITE), ("!selected", "#E5EBF2")], foreground=[("selected", self.NAVY), ("!selected", self.MUTED)])
        style.configure("Treeview", rowheight=28, font=("Segoe UI", 9), background=self.WHITE, fieldbackground=self.WHITE, foreground=self.TEXT)
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"), background="#EAF0F6", foreground=self.NAVY, padding=7)
        style.map("Treeview", background=[("selected", "#D9E9F8")], foreground=[("selected", self.NAVY)])

    def _build_shell(self) -> None:
        header = tk.Frame(self, bg=self.NAVY, height=76)
        header.pack(fill="x")
        header.pack_propagate(False)
        ttk.Label(header, text="АС «Автостанція»", style="Header.TLabel").pack(anchor="w", padx=24, pady=(10, 0))
        ttk.Label(header, text="Регулярні маршрути  •  рейси за датами  •  продаж квитків між зупинками", style="SubHeader.TLabel").pack(anchor="w", padx=25, pady=(2, 0))

        footer = tk.Frame(self, bg="#E8EEF5", height=30)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)
        self.status_var = tk.StringVar(value="Готово до роботи")
        tk.Label(footer, textvariable=self.status_var, bg="#E8EEF5", fg=self.MUTED, font=("Segoe UI", 9), anchor="w").pack(side="left", padx=18, fill="y")
        tk.Label(footer, text=f"База даних: {self.db_path.name}", bg="#E8EEF5", fg=self.MUTED, font=("Segoe UI", 9), anchor="e").pack(side="right", padx=18, fill="y")

        body = ttk.Frame(self, padding=(16, 12, 16, 8))
        body.pack(fill="both", expand=True)
        self.notebook = ttk.Notebook(body)
        self.notebook.pack(fill="both", expand=True)

    def _card(self, parent: tk.Widget, title: str, subtitle: str | None = None) -> ttk.Frame:
        card = ttk.Frame(parent, style="Card.TFrame", padding=12)
        if title:
            ttk.Label(card, text=title, style="Section.TLabel").pack(anchor="w")
        if subtitle:
            ttk.Label(card, text=subtitle, style="Muted.TLabel", wraplength=1100).pack(anchor="w", pady=(3, 8))
        return card

    def _make_tree(self, parent: tk.Widget, columns: list[tuple[str, str, int, str]], height: int = 10) -> ttk.Treeview:
        tree = ttk.Treeview(parent, columns=[c[0] for c in columns], show="headings", height=height, selectmode="browse")
        for key, title, width, anchor in columns:
            tree.heading(key, text=title)
            tree.column(key, width=width, minwidth=max(55, int(width * 0.55)), anchor=anchor, stretch=True)
        y_scroll = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        x_scroll = ttk.Scrollbar(parent, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        parent.rowconfigure(0, weight=1)
        parent.columnconfigure(0, weight=1)
        return tree

    def _field(self, parent: tk.Widget, label: str, variable: tk.StringVar, row: int, column: int, width: int = 28) -> ttk.Entry:
        wrapper = ttk.Frame(parent, style="Card.TFrame")
        wrapper.grid(row=row, column=column, sticky="ew", padx=(0 if column == 0 else 10, 10), pady=5)
        ttk.Label(wrapper, text=label, style="Card.TLabel").pack(anchor="w", pady=(0, 4))
        entry = ttk.Entry(wrapper, textvariable=variable, width=width)
        entry.pack(fill="x")
        return entry

    def _show_error(self, error: Exception) -> None:
        if isinstance(error, ConflictError):
            title = "Конфлікт даних"
        elif isinstance(error, DependencyError):
            title = "Неможливо виконати операцію"
        elif isinstance(error, NotFoundError):
            title = "Запис не знайдено"
        elif isinstance(error, ValidationError):
            title = "Перевірте введені дані"
        else:
            title = "Помилка"
        messagebox.showerror(title, str(error), parent=self)

    def _set_status(self, text: str) -> None:
        self.status_var.set(text)

    # ----------------------------- Вккадка 1 -----------------------------
    def _build_routes_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(tab, text="Маршрути та зупинки")
        form = self._card(
            tab, "Маршрут та послідовність зупинок",
            "Кожен рядок: Населений пункт | хвилини від початку маршруту | тариф від попередньої зупинки. Перша зупинка має значення 0 | 0.",
        )
        form.pack(fill="x", pady=(0, 10))
        row = ttk.Frame(form, style="Card.TFrame")
        row.pack(fill="x")
        self.route_code_var = tk.StringVar()
        self._field(row, "Код маршруту", self.route_code_var, 0, 0, 22)
        self.route_stops_text = ScrolledText(form, height=6, wrap="word", font=("Consolas", 10), relief="solid", borderwidth=1)
        self.route_stops_text.pack(fill="x", pady=(5, 8))
        buttons = ttk.Frame(form, style="Card.TFrame")
        buttons.pack(fill="x")
        self.route_save_button = ttk.Button(buttons, text="Додати маршрут", style="Accent.TButton", command=self._save_route)
        self.route_save_button.pack(side="left")
        ttk.Button(buttons, text="Очистити форму", command=self._clear_route_form).pack(side="left", padx=8)
        ttk.Button(buttons, text="Видалити вибраний", style="Danger.TButton", command=self._delete_route).pack(side="right")

        listing = self._card(tab, "Список маршрутів", "Для редагування виберіть маршрут. Якщо для нього вже створено розклад, змінювати послідовність зупинок не можна.")
        listing.pack(fill="both", expand=True)
        table = ttk.Frame(listing, style="Card.TFrame")
        table.pack(fill="both", expand=True, pady=(6, 0))
        self.routes_tree = self._make_tree(table, [
            ("id", "ID", 55, "center"), ("code", "Код", 100, "center"),
            ("path", "Послідовність населених пунктів", 700, "w"), ("count", "Зупинок", 80, "center"),
        ], height=10)
        self.routes_tree.bind("<<TreeviewSelect>>", self._on_route_select)
        self._route_selected_id: int | None = None

    def _save_route(self) -> None:
        try:
            stops = parse_stops_text(self.route_stops_text.get("1.0", "end"))
            if self._route_selected_id is None:
                route_id = self.routes.add_route(self.route_code_var.get(), stops)
                self._set_status(f"Маршрут додано (ID {route_id}).")
            else:
                self.routes.update_route(self._route_selected_id, self.route_code_var.get(), stops)
                self._set_status(f"Маршрут ID {self._route_selected_id} оновлено.")
            self._clear_route_form()
            self.refresh_all()
        except AppError as exc:
            self._show_error(exc)

    def _on_route_select(self, _event: Any = None) -> None:
        selection = self.routes_tree.selection()
        if not selection:
            return
        route_id = int(self.routes_tree.item(selection[0], "values")[0])
        try:
            route = self.routes.get_route(route_id)
            self._route_selected_id = route_id
            self.route_code_var.set(route["route_code"])
            self.route_stops_text.delete("1.0", "end")
            self.route_stops_text.insert("1.0", format_stops_text(route["stops"]))
            self.route_save_button.configure(text="Зберегти зміни")
        except AppError as exc:
            self._show_error(exc)

    def _clear_route_form(self) -> None:
        self._route_selected_id = None
        self.route_code_var.set("")
        self.route_stops_text.delete("1.0", "end")
        self.route_stops_text.edit_reset()
        self.route_stops_text.mark_set("insert", "1.0")
        self.route_save_button.configure(text="Додати маршрут")
        for item in self.routes_tree.selection():
            self.routes_tree.selection_remove(item)

    def _delete_route(self) -> None:
        if self._route_selected_id is None:
            messagebox.showinfo("Вибір маршруту", "Спочатку виберіть маршрут у таблиці.", parent=self)
            return
        if not messagebox.askyesno("Підтвердження", "Видалити вибраний маршрут? Маршрут із розкладом видалити не можна.", parent=self):
            return
        try:
            self.routes.delete_route(self._route_selected_id)
            self._clear_route_form()
            self.refresh_all()
            self._set_status("Маршрут видалено.")
        except AppError as exc:
            self._show_error(exc)

    # ----------------------------- Вкладка 2 --------------------------
    def _build_schedules_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(tab, text="Регулярний розклад")
        form = self._card(tab, "Параметри регулярного рейсу", "Дата не вводиться під час створення розкладу. Вкажіть час відправлення, дні тижня та кількість місць.")
        form.pack(fill="x", pady=(0, 10))
        grid = ttk.Frame(form, style="Card.TFrame")
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=2)
        grid.columnconfigure(1, weight=1)
        self.schedule_route_var = tk.StringVar()
        route_wrap = ttk.Frame(grid, style="Card.TFrame")
        route_wrap.grid(row=0, column=0, sticky="ew", padx=(0, 12), pady=5)
        ttk.Label(route_wrap, text="Маршрут", style="Card.TLabel").pack(anchor="w", pady=(0, 4))
        self.schedule_route_combo = ttk.Combobox(route_wrap, textvariable=self.schedule_route_var, state="readonly")
        self.schedule_route_combo.pack(fill="x")
        self.schedule_time_var = tk.StringVar(value="08:30")
        self.schedule_seats_var = tk.StringVar(value="30")
        self._field(grid, "Час відправлення (ГГ:ХХ)", self.schedule_time_var, 0, 1, 16)
        self._field(grid, "Кількість місць", self.schedule_seats_var, 0, 2, 14)
        days_wrap = ttk.Frame(form, style="Card.TFrame")
        days_wrap.pack(fill="x", pady=(8, 4))
        ttk.Label(days_wrap, text="Дні виконання:", style="Card.TLabel").pack(side="left", padx=(0, 10))
        self.weekday_vars: dict[int, tk.BooleanVar] = {}
        for day, label in self.WEEKDAYS:
            var = tk.BooleanVar(value=True)
            self.weekday_vars[day] = var
            ttk.Checkbutton(days_wrap, text=label, variable=var).pack(side="left", padx=5)
        buttons = ttk.Frame(form, style="Card.TFrame")
        buttons.pack(fill="x", pady=(8, 0))
        self.schedule_save_button = ttk.Button(buttons, text="Додати розклад", style="Accent.TButton", command=self._save_schedule)
        self.schedule_save_button.pack(side="left")
        ttk.Button(buttons, text="Очистити форму", command=self._clear_schedule_form).pack(side="left", padx=8)
        ttk.Button(buttons, text="Видалити вибраний", style="Danger.TButton", command=self._delete_schedule).pack(side="right")

        listing = self._card(tab, "Збережені розклади")
        listing.pack(fill="both", expand=True)
        table = ttk.Frame(listing, style="Card.TFrame")
        table.pack(fill="both", expand=True, pady=(8, 0))
        self.schedules_tree = self._make_tree(table, [
            ("id", "ID", 50, "center"), ("route", "Маршрут", 330, "w"),
            ("time", "Відправлення", 110, "center"), ("days", "Дні", 180, "center"),
            ("seats", "Місць", 80, "center"),
        ], height=11)
        self.schedules_tree.bind("<<TreeviewSelect>>", self._on_schedule_select)
        self._schedule_selected_id: int | None = None

    def _save_schedule(self) -> None:
        try:
            route_id = self._route_options.get(self.schedule_route_var.get())
            if route_id is None:
                raise ValidationError("Спочатку створіть маршрут та виберіть його.")
            weekdays = [day for day, var in self.weekday_vars.items() if var.get()]
            if self._schedule_selected_id is None:
                schedule_id = self.schedules.add_schedule(route_id, self.schedule_time_var.get(), weekdays, self.schedule_seats_var.get())
                self._set_status(f"Регулярний розклад додано (ID {schedule_id}).")
            else:
                self.schedules.update_schedule(self._schedule_selected_id, route_id, self.schedule_time_var.get(), weekdays, self.schedule_seats_var.get())
                self._set_status(f"Розклад ID {self._schedule_selected_id} оновлено.")
            self._clear_schedule_form()
            self.refresh_all()
        except AppError as exc:
            self._show_error(exc)

    def _on_schedule_select(self, _event: Any = None) -> None:
        selection = self.schedules_tree.selection()
        if not selection:
            return
        schedule_id = int(self.schedules_tree.item(selection[0], "values")[0])
        schedule = self.schedules.get_schedule(schedule_id)
        self._schedule_selected_id = schedule_id
        route_label = next((label for label, rid in self._route_options.items() if rid == schedule["route_id"]), "")
        self.schedule_route_var.set(route_label)
        self.schedule_time_var.set(schedule["departure_time"])
        for day, var in self.weekday_vars.items():
            var.set(day in mask_to_weekdays(schedule["weekdays_mask"]))
        self.schedule_seats_var.set(str(schedule["total_seats"]))
        self.schedule_save_button.configure(text="Зберегти зміни")

    def _clear_schedule_form(self) -> None:
        self._schedule_selected_id = None
        self.schedule_time_var.set("08:30")
        self.schedule_seats_var.set("30")
        for var in self.weekday_vars.values():
            var.set(True)
        self.schedule_save_button.configure(text="Додати розклад")
        for item in self.schedules_tree.selection():
            self.schedules_tree.selection_remove(item)

    def _delete_schedule(self) -> None:
        if self._schedule_selected_id is None:
            messagebox.showinfo("Вибір розкладу", "Спочатку виберіть розклад у таблиці.", parent=self)
            return
        if not messagebox.askyesno("Підтвердження", "Видалити вибраний розклад? Розклад із уже згенерованими рейсами видалити не можна.", parent=self):
            return
        try:
            self.schedules.delete_schedule(self._schedule_selected_id)
            self._clear_schedule_form()
            self.refresh_all()
            self._set_status("Розклад видалено.")
        except AppError as exc:
            self._show_error(exc)

    # ------------------------------- Вкладка 3 ----------------------------
    def _build_trips_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=12)
        self.notebook.add(tab, text="Рейси на дату")
        search = self._card(tab, "Пошук конкретних рейсів", "За вибраною датою програма автоматично створює рейси з регулярного розкладу, якщо вони виконуються цього дня.")
        search.pack(fill="x", pady=(0, 9))
        row = ttk.Frame(search, style="Card.TFrame")
        row.pack(fill="x", pady=(6, 0))
        self.trip_date_var = tk.StringVar(value=date.today().isoformat())
        self.trip_from_filter_var = tk.StringVar()
        self.trip_to_filter_var = tk.StringVar()
        self._inline_field(row, "Дата (РРРР-ММ-ДД)", self.trip_date_var, 13)
        self._inline_field(row, "Зупинка відправлення (необов'язково)", self.trip_from_filter_var, 20)
        self._inline_field(row, "Зупинка прибуття (необов'язково)", self.trip_to_filter_var, 20)
        ttk.Button(row, text="Знайти рейси", style="Accent.TButton", command=self._search_trips).pack(side="left", padx=5)

        listing = self._card(tab, "Рейси на вибрану дату", "Час на кінцевій зупинці розраховується за хвилинами від початку маршруту.")
        listing.pack(fill="both", expand=True)
        table = ttk.Frame(listing, style="Card.TFrame")
        table.pack(fill="both", expand=True, pady=(8, 0))
        self.trips_tree = self._make_tree(table, [
            ("id", "ID", 50, "center"), ("route", "Маршрут", 360, "w"),
            ("date", "Дата", 100, "center"), ("departure", "Відправлення", 110, "center"),
            ("arrival", "Прибуття", 110, "center"), ("seats", "Місць", 70, "center"),
            ("available", "Вільно на всьому маршруті", 150, "center"),
        ], height=15)
        ttk.Label(listing, text="Щоб оформити квиток, відкрийте вкладку «Квитки», завантажте потрібну дату та оберіть рейс і дві зупинки.", style="Muted.TLabel").pack(anchor="w", pady=(8, 0))

    def _inline_field(self, parent: tk.Widget, label: str, variable: tk.StringVar, width: int) -> None:
        wrapper = ttk.Frame(parent, style="Card.TFrame")
        wrapper.pack(side="left", padx=(0, 10))
        ttk.Label(wrapper, text=label, style="Card.TLabel").pack(anchor="w", pady=(0, 3))
        ttk.Entry(wrapper, textvariable=variable, width=width).pack()

    def _search_trips(self) -> None:
        try:
            trips = self.trips.list_trips(self.trip_date_var.get(), self.trip_from_filter_var.get(), self.trip_to_filter_var.get())
            self._populate_trips(trips)
            self._set_status(f"Знайдено рейсів: {len(trips)}.")
        except AppError as exc:
            self._show_error(exc)

    # ------------------------------ Вкладка 4 ----------------------------
    def _build_tickets_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(tab, text="Квитки між зупинками")
        pane = ttk.Panedwindow(tab, orient="horizontal")
        pane.pack(fill="both", expand=True)

        purchase_container = ttk.Frame(pane, style="Card.TFrame")
        purchase_canvas = tk.Canvas(
            purchase_container,
            background=self.WHITE,
            highlightthickness=0,
            borderwidth=0,
            width=430,
        )
        purchase_scrollbar = ttk.Scrollbar(
            purchase_container, orient="vertical", command=purchase_canvas.yview
        )
        purchase_canvas.configure(yscrollcommand=purchase_scrollbar.set)
        purchase_scrollbar.pack(side="right", fill="y")
        purchase_canvas.pack(side="left", fill="both", expand=True)

        purchase = self._card(
            purchase_canvas,
            "Оформлення квитка",
            "Те саме місце можна продати повторно після висадки попереднього пасажира. "
            "Прокручуйте цю панель, щоб дістатися до всіх кнопок.",
        )
        purchase_window = purchase_canvas.create_window(
            (0, 0), window=purchase, anchor="nw"
        )
        self.ticket_purchase_frame = purchase

        def _update_purchase_scroll_region(_event: Any = None) -> None:
            purchase_canvas.configure(scrollregion=purchase_canvas.bbox("all"))

        def _fit_purchase_width(event: Any) -> None:
            purchase_canvas.itemconfigure(purchase_window, width=event.width)

        purchase.bind("<Configure>", _update_purchase_scroll_region)
        purchase_canvas.bind("<Configure>", _fit_purchase_width)
        self.ticket_purchase_canvas = purchase_canvas

        # Mouse-wheel scrolling works on Windows/macOS and on Linux. The
        # handler scrolls only while the pointer is over the purchase panel.
        self.bind_all("<MouseWheel>", self._scroll_ticket_purchase, add="+")
        self.bind_all("<Button-4>", self._scroll_ticket_purchase, add="+")
        self.bind_all("<Button-5>", self._scroll_ticket_purchase, add="+")

        pane.add(purchase_container, weight=1)
        purchase.configure(padding=8)

        self.ticket_date_var = tk.StringVar(value=date.today().isoformat())
        self.ticket_trip_var = tk.StringVar()
        self.ticket_boarding_var = tk.StringVar()
        self.ticket_alighting_var = tk.StringVar()
        self.ticket_seat_var = tk.StringVar()
        self.passenger_name_var = tk.StringVar()
        self.passenger_phone_var = tk.StringVar()
        self.ticket_price_display_var = tk.StringVar(value="-")
        self.ticket_available_display_var = tk.StringVar(value="Завантажте рейси на дату")

        date_row = ttk.Frame(purchase, style="Card.TFrame")
        date_row.pack(fill="x", pady=(10, 0))
        ttk.Label(date_row, text="Дата рейсу", style="Card.TLabel").pack(anchor="w", pady=(0, 3))
        ttk.Entry(date_row, textvariable=self.ticket_date_var).pack(side="left", fill="x", expand=True)
        ttk.Button(date_row, text="Завантажити", command=self._load_ticket_trips).pack(side="left", padx=(7, 0))

        self._ticket_combo(purchase, "Рейс", self.ticket_trip_var, "ticket_trip_combo", self._on_ticket_trip_change)
        self._ticket_combo(purchase, "Зупинка посадки", self.ticket_boarding_var, "ticket_boarding_combo", self._on_boarding_change)
        self._ticket_combo(purchase, "Зупинка висадки", self.ticket_alighting_var, "ticket_alighting_combo", self._on_segment_change)
        self._ticket_combo(purchase, "Номер місця на вибраній ділянці", self.ticket_seat_var, "ticket_seat_combo", None)

        ttk.Label(purchase, text="ПІБ пасажира", style="Card.TLabel").pack(anchor="w", pady=(6, 2))
        ttk.Entry(purchase, textvariable=self.passenger_name_var).pack(fill="x")
        ttk.Label(purchase, text="Номер телефону (необов'язково)", style="Card.TLabel").pack(anchor="w", pady=(5, 2))
        ttk.Entry(purchase, textvariable=self.passenger_phone_var).pack(fill="x")

        summary = tk.Frame(purchase, bg="#EFF5FB", padx=12, pady=9)
        summary.pack(fill="x", pady=(8, 6))
        tk.Label(summary, text="Вартість ділянки", bg="#EFF5FB", fg=self.MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        tk.Label(summary, textvariable=self.ticket_price_display_var, bg="#EFF5FB", fg=self.NAVY, font=("Segoe UI", 16, "bold")).pack(anchor="w", pady=(1, 4))
        tk.Label(summary, textvariable=self.ticket_available_display_var, bg="#EFF5FB", fg=self.MUTED, font=("Segoe UI", 9), wraplength=360, justify="left").pack(anchor="w")
        action_row = ttk.Frame(purchase, style="Card.TFrame")
        action_row.pack(fill="x")
        self.ticket_purchase_action_row = action_row
        ttk.Button(action_row, text="Оформити квиток", style="Accent.TButton", command=self._purchase_ticket).pack(side="left", fill="x", expand=True)
        ttk.Button(action_row, text="Очистити", command=self._clear_ticket_form).pack(side="left", padx=(6, 0))

        right = self._card(pane, "Оформлені квитки", "Подвійне натискання відкриває деталі квитка.")
        pane.add(right, weight=2)
        filter_row = ttk.Frame(right, style="Card.TFrame")
        filter_row.pack(fill="x", pady=(9, 8))
        self.ticket_search_var = tk.StringVar()
        ttk.Label(filter_row, text="Номер квитка", style="Card.TLabel").pack(side="left")
        ttk.Entry(filter_row, textvariable=self.ticket_search_var, width=12).pack(side="left", padx=8)
        ttk.Button(filter_row, text="Знайти", command=self._search_ticket).pack(side="left")
        ttk.Button(filter_row, text="Усі квитки", command=self._clear_ticket_search).pack(side="left", padx=6)
        table = ttk.Frame(right, style="Card.TFrame")
        table.pack(fill="both", expand=True)
        self.tickets_tree = self._make_tree(table, [
            ("id", "№ квитка", 55, "center"), ("trip", "Рейс / дата", 125, "w"),
            ("segment", "Ділянка", 145, "w"), ("passenger", "Пасажир", 125, "w"),
            ("seat", "Місце", 50, "center"), ("price", "грн", 65, "e"),
        ], height=15)
        self.tickets_tree.bind("<Double-1>", self._show_selected_ticket)
        ttk.Button(right, text="Переглянути вибраний квиток", command=self._show_selected_ticket).pack(anchor="e", pady=(8, 0))
        self._ticket_trip_options: dict[str, int] = {}
        self._boarding_options: dict[str, int] = {}
        self._alighting_options: dict[str, int] = {}

    def _scroll_ticket_purchase(self, event: Any) -> str | None:
        """Scroll the ticket form only when the pointer is over its panel."""
        canvas = getattr(self, "ticket_purchase_canvas", None)
        if canvas is None:
            return None
        pointer_x = self.winfo_pointerx()
        pointer_y = self.winfo_pointery()
        left = canvas.winfo_rootx()
        top = canvas.winfo_rooty()
        right = left + canvas.winfo_width()
        bottom = top + canvas.winfo_height()
        if not (left <= pointer_x <= right and top <= pointer_y <= bottom):
            return None

        if getattr(event, "num", None) == 4:
            units = -1
        elif getattr(event, "num", None) == 5:
            units = 1
        else:
            delta = getattr(event, "delta", 0)
            if not delta:
                return None
            units = -1 if delta > 0 else 1
        canvas.yview_scroll(units, "units")
        return "break"

    def _ticket_combo(self, parent: ttk.Frame, label: str, variable: tk.StringVar, attr: str, callback: Any) -> None:
        ttk.Label(parent, text=label, style="Card.TLabel").pack(anchor="w", pady=(5, 2))
        combo = ttk.Combobox(parent, textvariable=variable, state="readonly")
        combo.pack(fill="x")
        if callback:
            combo.bind("<<ComboboxSelected>>", callback)
        setattr(self, attr, combo)

    def _load_ticket_trips(self) -> None:
        try:
            trips = self.trips.list_trips(self.ticket_date_var.get())
            self._ticket_trip_options = {}
            values = []
            for trip in trips:
                label = f"#{trip['trip_id']} | {trip['route_code']} | {trip['departure_at'][11:]} | {trip['departure_point']} → {trip['destination_point']}"
                self._ticket_trip_options[label] = int(trip["trip_id"])
                values.append(label)
            self.ticket_trip_combo.configure(values=values)
            self.ticket_trip_var.set("")
            self._clear_segment_choices()
            self.ticket_available_display_var.set(f"Знайдено рейсів: {len(trips)}")
            self._set_status(f"Рейси на {self.ticket_date_var.get()} завантажено.")
        except AppError as exc:
            self._show_error(exc)

    def _on_ticket_trip_change(self, _event: Any = None) -> None:
        trip_id = self._ticket_trip_options.get(self.ticket_trip_var.get())
        if trip_id is None:
            return
        try:
            trip = self.trips.get_trip(trip_id)
            stops = self.routes.get_stops(trip["route_id"])
            self._boarding_options = {}
            values = []
            for stop in stops[:-1]:
                label = f"{stop['stop_order']}. {stop['settlement_name']}"
                self._boarding_options[label] = int(stop["stop_id"])
                values.append(label)
            self.ticket_boarding_combo.configure(values=values)
            self.ticket_boarding_var.set("")
            self._alighting_options = {}
            self.ticket_alighting_combo.configure(values=[])
            self.ticket_alighting_var.set("")
            self.ticket_seat_combo.configure(values=[])
            self.ticket_seat_var.set("")
            self.ticket_price_display_var.set("-")
            self.ticket_available_display_var.set(f"Місць у автобусі: {trip['total_seats']}. Оберіть ділянку.")
        except AppError as exc:
            self._show_error(exc)

    def _on_boarding_change(self, _event: Any = None) -> None:
        trip_id = self._ticket_trip_options.get(self.ticket_trip_var.get())
        boarding_id = self._boarding_options.get(self.ticket_boarding_var.get())
        if trip_id is None or boarding_id is None:
            return
        trip = self.trips.get_trip(trip_id)
        stops = self.routes.get_stops(trip["route_id"])
        boarding_order = next(s["stop_order"] for s in stops if s["stop_id"] == boarding_id)
        self._alighting_options = {}
        values = []
        for stop in stops:
            if stop["stop_order"] > boarding_order:
                label = f"{stop['stop_order']}. {stop['settlement_name']}"
                self._alighting_options[label] = int(stop["stop_id"])
                values.append(label)
        self.ticket_alighting_combo.configure(values=values)
        self.ticket_alighting_var.set("")
        self.ticket_seat_combo.configure(values=[])
        self.ticket_seat_var.set("")
        self.ticket_price_display_var.set("-")
        self.ticket_available_display_var.set("Оберіть зупинку висадки.")

    def _on_segment_change(self, _event: Any = None) -> None:
        trip_id = self._ticket_trip_options.get(self.ticket_trip_var.get())
        boarding_id = self._boarding_options.get(self.ticket_boarding_var.get())
        alighting_id = self._alighting_options.get(self.ticket_alighting_var.get())
        if None in (trip_id, boarding_id, alighting_id):
            return
        try:
            seats = self.trips.available_seats(trip_id, boarding_id, alighting_id)
            price = self.tickets.calculate_fare(trip_id, boarding_id, alighting_id)
            trip = self.trips.get_trip(trip_id)
            values = [str(seat) for seat in seats]
            self.ticket_seat_combo.configure(values=values)
            self.ticket_seat_var.set(values[0] if values else "")
            self.ticket_price_display_var.set(f"{price:.2f} грн")
            self.ticket_available_display_var.set(f"Вільних місць на цій ділянці: {len(seats)} із {trip['total_seats']}")
        except AppError as exc:
            self._show_error(exc)

    def _purchase_ticket(self) -> None:
        trip_id = self._ticket_trip_options.get(self.ticket_trip_var.get())
        boarding_id = self._boarding_options.get(self.ticket_boarding_var.get())
        alighting_id = self._alighting_options.get(self.ticket_alighting_var.get())
        if None in (trip_id, boarding_id, alighting_id):
            messagebox.showinfo("Ділянка маршруту", "Оберіть рейс, зупинку посадки та зупинку висадки.", parent=self)
            return
        try:
            ticket_id = self.tickets.purchase_ticket(
                trip_id, self.passenger_name_var.get(), self.passenger_phone_var.get(),
                self.ticket_seat_var.get(), boarding_id, alighting_id,
            )
            ticket = self.tickets.get_ticket(ticket_id)
            self._load_ticket_trips()
            self._populate_tickets(self.tickets.list_tickets())
            self._show_ticket_receipt(ticket)
            self._set_status(f"Квиток №{ticket_id} успішно оформлено.")
            # Keep the same selected trip and segment so the operator can sell another seat.
            self.ticket_trip_var.set(next((k for k, v in self._ticket_trip_options.items() if v == trip_id), ""))
            self._on_ticket_trip_change()
            self.ticket_boarding_var.set(next((k for k, v in self._boarding_options.items() if v == boarding_id), ""))
            self._on_boarding_change()
            self.ticket_alighting_var.set(next((k for k, v in self._alighting_options.items() if v == alighting_id), ""))
            self._on_segment_change()
            self.passenger_name_var.set("")
            self.passenger_phone_var.set("")
        except AppError as exc:
            self._show_error(exc)
            self._on_segment_change()

    def _show_ticket_receipt(self, ticket: dict[str, Any]) -> None:
        window = tk.Toplevel(self)
        window.title(f"Квиток №{ticket['ticket_id']}")
        window.configure(bg=self.WHITE)
        window.resizable(False, False)
        panel = tk.Frame(window, bg=self.WHITE, padx=24, pady=20)
        panel.pack(fill="both", expand=True)
        tk.Label(panel, text="АВТОСТАНЦІЯ", bg=self.WHITE, fg=self.NAVY, font=("Segoe UI", 16, "bold")).pack(anchor="center")
        tk.Label(panel, text=f"КВИТОК № {ticket['ticket_id']}", bg=self.WHITE, fg=self.BLUE, font=("Segoe UI", 12, "bold")).pack(anchor="center", pady=(4, 14))
        lines = [
            ("Маршрут", f"{ticket['route_code']} — {ticket['boarding_point']} → {ticket['alighting_point']}"),
            ("Посадка", ticket["boarding_at"]),
            ("Висадка", ticket["alighting_at"]),
            ("Пасажир", ticket["passenger_full_name"]),
            ("Телефон", ticket["passenger_phone"] or "не вказано"),
            ("Місце", str(ticket["seat_number"])),
            ("Вартість", f"{float(ticket['price_at_purchase']):.2f} грн"),
            ("Дата придбання", ticket["purchase_at"]),
        ]
        for label, value in lines:
            row = tk.Frame(panel, bg=self.WHITE)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=f"{label}:", bg=self.WHITE, fg=self.MUTED, width=16, anchor="w", font=("Segoe UI", 9)).pack(side="left")
            tk.Label(row, text=value, bg=self.WHITE, fg=self.TEXT, anchor="w", font=("Segoe UI", 9, "bold"), wraplength=350, justify="left").pack(side="left", fill="x", expand=True)
        ttk.Button(panel, text="Закрити", command=window.destroy).pack(anchor="e", pady=(16, 0))
        window.transient(self)
        window.grab_set()

    def _search_ticket(self) -> None:
        try:
            tickets = self.tickets.list_tickets(self.ticket_search_var.get())
            self._populate_tickets(tickets)
            self._set_status(f"Знайдено квитків: {len(tickets)}.")
        except AppError as exc:
            self._show_error(exc)

    def _clear_ticket_search(self) -> None:
        self.ticket_search_var.set("")
        self._populate_tickets(self.tickets.list_tickets())

    def _show_selected_ticket(self, _event: Any = None) -> None:
        selection = self.tickets_tree.selection()
        if not selection:
            messagebox.showinfo("Вибір квитка", "Спочатку виберіть квиток у таблиці.", parent=self)
            return
        ticket_id = int(self.tickets_tree.item(selection[0], "values")[0])
        try:
            self._show_ticket_receipt(self.tickets.get_ticket(ticket_id))
        except AppError as exc:
            self._show_error(exc)

    def _clear_segment_choices(self) -> None:
        self._boarding_options = {}
        self._alighting_options = {}
        self.ticket_boarding_combo.configure(values=[])
        self.ticket_alighting_combo.configure(values=[])
        self.ticket_seat_combo.configure(values=[])
        self.ticket_boarding_var.set("")
        self.ticket_alighting_var.set("")
        self.ticket_seat_var.set("")
        self.ticket_price_display_var.set("-")

    def _clear_ticket_form(self) -> None:
        self.ticket_trip_var.set("")
        self.ticket_trip_combo.configure(values=[])
        self._ticket_trip_options = {}
        self._clear_segment_choices()
        self.passenger_name_var.set("")
        self.passenger_phone_var.set("")
        self.ticket_available_display_var.set("Завантажте рейси на дату")

    # ------------------------------- Refresh -------------------------------
    def refresh_all(self) -> None:
        self._populate_routes(self.routes.list_routes())
        self._refresh_route_combos()
        self._populate_schedules(self.schedules.list_schedules())
        try:
            self._populate_trips(self.trips.list_trips(self.trip_date_var.get()))
        except (AppError, AttributeError):
            pass
        self._populate_tickets(self.tickets.list_tickets())
        if hasattr(self, "ticket_date_var"):
            self._load_ticket_trips()

    def _populate_routes(self, routes: list[dict[str, Any]]) -> None:
        for item in self.routes_tree.get_children():
            self.routes_tree.delete(item)
        for route in routes:
            stops = self.routes.get_stops(route["route_id"])
            path = " → ".join(stop["settlement_name"] for stop in stops)
            self.routes_tree.insert("", "end", values=(route["route_id"], route["route_code"], path, route["stops_count"]))

    def _refresh_route_combos(self) -> None:
        self._route_options: dict[str, int] = {}
        values = []
        for route in self.routes.list_routes():
            label = f"{route['route_code']} | {route['departure_point']} → {route['destination_point']}"
            self._route_options[label] = int(route["route_id"])
            values.append(label)
        for combo, variable in [
            (self.schedule_route_combo, self.schedule_route_var),
        ]:
            combo.configure(values=values)
            if variable.get() not in self._route_options:
                variable.set(values[0] if values else "")

    def _populate_schedules(self, schedules: list[dict[str, Any]]) -> None:
        for item in self.schedules_tree.get_children():
            self.schedules_tree.delete(item)
        for schedule in schedules:
            route = f"{schedule['route_code']} | {schedule['departure_point']} → {schedule['destination_point']}"
            self.schedules_tree.insert("", "end", values=(schedule["schedule_id"], route, schedule["departure_time"], schedule["weekdays_text"], schedule["total_seats"]))

    def _populate_trips(self, trips: list[dict[str, Any]]) -> None:
        if not hasattr(self, "trips_tree"):
            return
        for item in self.trips_tree.get_children():
            self.trips_tree.delete(item)
        for trip in trips:
            route = f"{trip['route_code']} | {trip['departure_point']} → {trip['destination_point']}"
            self.trips_tree.insert("", "end", values=(trip["trip_id"], route, trip["service_date"], trip["departure_at"][11:], trip["arrival_at"], trip["total_seats"], trip["available_seats"]))

    def _populate_tickets(self, tickets: list[dict[str, Any]]) -> None:
        if not hasattr(self, "tickets_tree"):
            return
        for item in self.tickets_tree.get_children():
            self.tickets_tree.delete(item)
        for ticket in tickets:
            trip_label = f"{ticket['route_code']} | {ticket['service_date']} {ticket['departure_time']}"
            segment = f"{ticket['boarding_point']} → {ticket['alighting_point']}"
            self.tickets_tree.insert("", "end", values=(ticket["ticket_id"], trip_label, segment, ticket["passenger_full_name"], ticket["seat_number"], f"{float(ticket['price_at_purchase']):.2f}"))

