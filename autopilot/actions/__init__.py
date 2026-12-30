"""Importing this package registers every built-in action.

To add a new action: create a module here with an ``@register``-decorated
``Action`` subclass and import it below. The canvas palette, inspector and
engine pick it up automatically.
"""
from . import flow, browser, vision, input, notify, system  # noqa: F401
