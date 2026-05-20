def get_main_window(widget=None):
    current = widget
    while current is not None:
        if current.__class__.__name__ == "MainWindow":
            return current
        current = current.parent() if hasattr(current, "parent") else None
    return None

