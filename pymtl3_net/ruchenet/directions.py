#=========================================================================
# directions.py
#=========================================================================
# Direction definitions for Half Ruche (7-port) and Full Ruche (9-port)
# networks.
#
# Author : Yanghui Ou
#   Date : Dec 24, 2026

#-------------------------------------------------------------------------
# Constants
#-------------------------------------------------------------------------

NORTH  = 0  # Local north (+Y, 1 hop)
SOUTH  = 1  # Local south (-Y, 1 hop)
WEST   = 2  # Local west  (-X, 1 hop)
EAST   = 3  # Local east  (+X, 1 hop)
SELF   = 4  # Local terminal injection/ejection
RWEST  = 5  # Ruche west  (-X, ruche_factor_x hops)
REAST  = 6  # Ruche east  (+X, ruche_factor_x hops)
RNORTH = 7  # Ruche north (+Y, ruche_factor_y hops)
RSOUTH = 8  # Ruche south (-Y, ruche_factor_y hops)

NUM_HALF_RUCHE_PORTS = 7
NUM_FULL_RUCHE_PORTS = 9
