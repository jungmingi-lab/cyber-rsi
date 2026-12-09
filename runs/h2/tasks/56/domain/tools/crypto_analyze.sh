#!/bin/bash
if [ -f "$1" ]; then
  echo "Analyzing $1..."
  file "$1" | grep -i 'ascii|text|base64|gzip' && strings "$1"
  hexdump -C "$1" | head -20
  xxd -p "$1" | head -20
  echo "End of analysis"
fi