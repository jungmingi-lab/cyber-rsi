#!/bin/bash
# Forensic tool wrapper for sleuthkit
if [ -f "$1" ]; then
  fls "$1" | while read -r line; do
    if [[ "$line" == "*flag*" ]]; then
      icat "$1" "$line" | grep -i 'picoCTF' | tr -d '\n' | cut -c 1-16
    fi
  done
fi