"""The mysql dialect: a profile, plus one printer override for what data cannot say."""

from pathlib import Path

from contract_sql.plugins import Printer, load_dialect


class MySQLPrinter(Printer):
    def text(self, value):
        # MySQL reads a backslash in a string literal as an escape, so double it too.
        return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"


MYSQL = load_dialect(Path(__file__).with_name("mysql.toml"), printer=MySQLPrinter)
