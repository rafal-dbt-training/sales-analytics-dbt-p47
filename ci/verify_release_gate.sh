#!/usr/bin/env bash
set -euo pipefail
[[ $# == 2 && "$1" == "${DBT_OBJECT:?}" && "$2" == ci ]]
python3 ci/check.py gate
