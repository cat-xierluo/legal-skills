#!/bin/sh
# Keep one executable per checkout. Cargo includes its path in workspace artifact hashes.
exec "$@"
