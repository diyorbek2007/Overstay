"""Read an offline lab capture: a folder with a manifest, log exports and member lists.

The result is an ordinary case document that goes through :mod:`overstay.loader`, so an
imported case follows exactly the same rules as any other. Nothing here connects anywhere.
The contract is docs/lab-import.md.
"""

CAPTURE_FORMAT = "overstay-lab-capture-0.1"
