#=========================================================================
# directions.py
#=========================================================================
# Direction definitions for 7-port Half Ruche networks.
#
# Author : Yanghui Ou
#   Date : Dec 24, 2026

#-------------------------------------------------------------------------
# Constants
#-------------------------------------------------------------------------

NORTH = 0  # Local north (+Y)
SOUTH = 1  # Local south (-Y)
WEST  = 2  # Local west  (-X, 1 hop)
EAST  = 3  # Local east  (+X, 1 hop)
SELF  = 4  # Local terminal injection/ejection
RWEST = 5  # Ruche west  (-X, ruche_factor hops)
REAST = 6  # Ruche east  (+X, ruche_factor hops)

NUM_HALF_RUCHE_PORTS = 7
