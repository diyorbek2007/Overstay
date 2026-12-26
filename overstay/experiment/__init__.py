"""Policy experiments on a fictional organization (docs/experiments.md).

``generate`` invents what truly happened and then what the records show of it.
``approaches`` reads only the records. ``compare`` is the only module that puts
their output next to the reference labels. Nothing here touches the database or
changes an operational recommendation.
"""

EXPERIMENT_VERSION = "policy-experiment-1.0"
GENERATOR_VERSION = "lab-organization-1.0"
