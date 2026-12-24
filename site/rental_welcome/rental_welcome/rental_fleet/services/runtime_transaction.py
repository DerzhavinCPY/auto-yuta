"""Граница сохранения карточки внутри текущей транзакции Frappe."""
from contextlib import contextmanager
from uuid import uuid4


@contextmanager
def runtime_vehicle_transaction():
    import frappe

    db = frappe.db
    names = ("before_commit", "after_commit", "before_rollback", "after_rollback")
    queues = {name: getattr(db, name) for name in names}
    sizes = {name: len(queue) for name, queue in queues.items()}
    point = "fleet_vehicle_" + uuid4().hex
    db.savepoint(point)
    try:
        yield
    except Exception as original:
        errors = []

        def run_tail(name):
            queue = queues[name]
            while len(queue) > sizes[name]:
                for callback in queue.cut(sizes[name]):
                    try:
                        callback()
                    except Exception as exc:
                        errors.append(exc)

        run_tail("before_rollback")
        try:
            db.rollback(save_point=point)
        except Exception as exc:
            # При неизвестном состоянии SQL нельзя удалять физические файлы.
            raise ExceptionGroup("Не подтверждён откат карточки", [original, *errors, exc]) from None
        run_tail("after_rollback")
        for name, queue in queues.items():
            queue.truncate(sizes[name])
        db.release_savepoint(point)
        if errors:
            raise ExceptionGroup("Ошибка при откате карточки", [original, *errors]) from None
        raise
    else:
        db.release_savepoint(point)
