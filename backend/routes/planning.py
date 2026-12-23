from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from db import get_connection

planning_bp = Blueprint("planning", __name__)

def require_customer():
    if get_jwt().get("role") != "customer":
        return jsonify({"error": "Only customers can manage event planning"}), 403
    return None

def get_own_event(cursor, event_id, customer_id):
    cursor.execute(
        "SELECT event_id, budget FROM events WHERE event_id = %s AND customer_id = %s",
        (event_id, customer_id)
    )
    return cursor.fetchone()

def get_own_task(cursor, task_id, customer_id):
    cursor.execute(
        """SELECT t.* FROM event_tasks t
           JOIN events e ON t.event_id = e.event_id
           WHERE t.task_id = %s AND e.customer_id = %s""",
        (task_id, customer_id)
    )
    return cursor.fetchone()

def get_own_expense(cursor, expense_id, customer_id):
    cursor.execute(
        """SELECT x.expense_id FROM expenses x
           JOIN events e ON x.event_id = e.event_id
           WHERE x.expense_id = %s AND e.customer_id = %s""",
        (expense_id, customer_id)
    )
    return cursor.fetchone()

# ---------- Tasks ----------

@planning_bp.route("/api/events/<int:event_id>/tasks", methods=["POST"])
@jwt_required()
def add_task(event_id):
    denied = require_customer()
    if denied:
        return denied

    customer_id = int(get_jwt_identity())
    data = request.get_json() or {}
    title = (data.get("title") or "").strip()
    priority = data.get("priority") or "medium"
    due_date = data.get("due_date") or None

    if not title:
        return jsonify({"error": "Task title is required"}), 400
    if priority not in ["low", "medium", "high"]:
        return jsonify({"error": "Priority must be low, medium or high"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            if not get_own_event(cursor, event_id, customer_id):
                return jsonify({"error": "Event not found"}), 404
            cursor.execute(
                "INSERT INTO event_tasks (event_id, title, priority, due_date) VALUES (%s, %s, %s, %s)",
                (event_id, title, priority, due_date)
            )
            task_id = cursor.lastrowid
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Task added", "task_id": task_id}), 201

@planning_bp.route("/api/events/<int:event_id>/tasks", methods=["GET"])
@jwt_required()
def list_tasks(event_id):
    denied = require_customer()
    if denied:
        return denied

    customer_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            if not get_own_event(cursor, event_id, customer_id):
                return jsonify({"error": "Event not found"}), 404
            cursor.execute(
                "SELECT * FROM event_tasks WHERE event_id = %s ORDER BY is_completed, due_date",
                (event_id,)
            )
            tasks = cursor.fetchall()
    finally:
        conn.close()

    for task in tasks:
        task["due_date"] = str(task["due_date"]) if task["due_date"] else None
        task["created_at"] = str(task["created_at"])
        task["is_completed"] = bool(task["is_completed"])
    return jsonify(tasks), 200

@planning_bp.route("/api/tasks/<int:task_id>", methods=["PUT"])
@jwt_required()
def update_task(task_id):
    denied = require_customer()
    if denied:
        return denied

    customer_id = int(get_jwt_identity())
    data = request.get_json() or {}

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            task = get_own_task(cursor, task_id, customer_id)
            if not task:
                return jsonify({"error": "Task not found"}), 404

            # Keep the current value for any field not sent in the request
            title = (data.get("title", task["title"]) or "").strip()
            priority = data.get("priority", task["priority"])
            due_date = data.get("due_date", task["due_date"]) or None
            is_completed = 1 if data.get("is_completed", bool(task["is_completed"])) else 0

            if not title:
                return jsonify({"error": "Task title is required"}), 400
            if priority not in ["low", "medium", "high"]:
                return jsonify({"error": "Priority must be low, medium or high"}), 400

            cursor.execute(
                """UPDATE event_tasks SET title = %s, priority = %s, due_date = %s, is_completed = %s
                   WHERE task_id = %s""",
                (title, priority, due_date, is_completed, task_id)
            )
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Task updated"}), 200

@planning_bp.route("/api/tasks/<int:task_id>", methods=["DELETE"])
@jwt_required()
def delete_task(task_id):
    denied = require_customer()
    if denied:
        return denied

    customer_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            if not get_own_task(cursor, task_id, customer_id):
                return jsonify({"error": "Task not found"}), 404
            cursor.execute("DELETE FROM event_tasks WHERE task_id = %s", (task_id,))
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Task deleted"}), 200

# ---------- Expenses ----------

@planning_bp.route("/api/events/<int:event_id>/expenses", methods=["POST"])
@jwt_required()
def add_expense(event_id):
    denied = require_customer()
    if denied:
        return denied

    customer_id = int(get_jwt_identity())
    data = request.get_json() or {}
    category = data.get("category") or ""
    description = (data.get("description") or "").strip()
    amount = data.get("amount")
    expense_date = data.get("expense_date") or None

    if category not in ["venue", "catering", "photography", "decoration", "other"]:
        return jsonify({"error": "Invalid expense category"}), 400
    if amount is None:
        return jsonify({"error": "Amount is required"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            if not get_own_event(cursor, event_id, customer_id):
                return jsonify({"error": "Event not found"}), 404
            cursor.execute(
                """INSERT INTO expenses (event_id, category, description, amount, expense_date)
                   VALUES (%s, %s, %s, %s, %s)""",
                (event_id, category, description, amount, expense_date)
            )
            expense_id = cursor.lastrowid
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Expense added", "expense_id": expense_id}), 201

@planning_bp.route("/api/events/<int:event_id>/expenses", methods=["GET"])
@jwt_required()
def list_expenses(event_id):
    denied = require_customer()
    if denied:
        return denied

    customer_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            if not get_own_event(cursor, event_id, customer_id):
                return jsonify({"error": "Event not found"}), 404
            cursor.execute(
                "SELECT * FROM expenses WHERE event_id = %s ORDER BY expense_date, expense_id",
                (event_id,)
            )
            expenses = cursor.fetchall()
    finally:
        conn.close()

    for expense in expenses:
        expense["amount"] = float(expense["amount"])
        expense["expense_date"] = str(expense["expense_date"]) if expense["expense_date"] else None
        expense["created_at"] = str(expense["created_at"])
    return jsonify(expenses), 200

@planning_bp.route("/api/expenses/<int:expense_id>", methods=["DELETE"])
@jwt_required()
def delete_expense(expense_id):
    denied = require_customer()
    if denied:
        return denied

    customer_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            if not get_own_expense(cursor, expense_id, customer_id):
                return jsonify({"error": "Expense not found"}), 404
            cursor.execute("DELETE FROM expenses WHERE expense_id = %s", (expense_id,))
        conn.commit()
    finally:
        conn.close()

    return jsonify({"message": "Expense deleted"}), 200

# ---------- Budget summary ----------

@planning_bp.route("/api/events/<int:event_id>/budget", methods=["GET"])
@jwt_required()
def budget_summary(event_id):
    denied = require_customer()
    if denied:
        return denied

    customer_id = int(get_jwt_identity())
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            event = get_own_event(cursor, event_id, customer_id)
            if not event:
                return jsonify({"error": "Event not found"}), 404

            cursor.execute(
                "SELECT COALESCE(SUM(amount), 0) AS total FROM expenses WHERE event_id = %s",
                (event_id,)
            )
            total_spent = float(cursor.fetchone()["total"])

            cursor.execute(
                """SELECT category, SUM(amount) AS total FROM expenses
                   WHERE event_id = %s GROUP BY category""",
                (event_id,)
            )
            by_category = cursor.fetchall()
    finally:
        conn.close()

    budget = float(event["budget"])
    for row in by_category:
        row["total"] = float(row["total"])

    return jsonify({
        "initial_budget": budget,
        "total_spent": total_spent,
        "remaining_budget": round(budget - total_spent, 2),
        "by_category": by_category
    }), 200