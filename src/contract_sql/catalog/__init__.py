"""The catalog and its adapters. catalog.py holds the Catalog and the name resolver.
Each other module is an adapter that reads one model format into a Catalog."""

from .catalog import Catalog, Dimension, Edge, Metric
