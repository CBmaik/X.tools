from PyQt6.QtWidgets import QApplication, QWidget


class TestOverlay:
    def test_overlay(self):
        QApplication.instance() or QApplication([])
        print("before import", flush=True)
        from components.table_loading_overlay import TableLoadingOverlay

        print("before create", flush=True)
        p = QWidget()
        o = TableLoadingOverlay(p)
        print("created", flush=True)
        o.set_message("x")
        print("set_message ok", flush=True)
