"""InsightHub AI: a multi-agent news and data intelligence platform."""

import warnings

__author__ = "Yuvraj Thorat"
__version__ = "1.3.0"

# urllib3, which other packages bring along, announces an option that InsightHub does not use.
warnings.filterwarnings("ignore", message="SOCKS support in urllib3")
