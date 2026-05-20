class SidebarAnimationManager:
    def __init__(self, sidebar):
        self.sidebar = sidebar

    def toggle_sidebar(self):
        self.sidebar.setFixedWidth(70 if self.sidebar.width() > 70 else 180)

