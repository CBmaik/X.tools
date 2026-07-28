"""ALM workspace package for X.tools."""

def __getattr__(name):
    if name == 'AlmWorkspace':
        from components.alm.alm_workspace import AlmWorkspace
        return AlmWorkspace
    raise AttributeError(name)

__all__ = ['AlmWorkspace']
