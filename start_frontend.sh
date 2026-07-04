#!/bin/bash

echo "======================================="
echo "       Frontend Application Launcher"
echo "======================================="

cd "$(dirname "$0")"

echo "Current directory: $(pwd)"

echo "Checking Python environment..."
python3 --version >/dev/null 2>&1
if [ $? -ne 0 ]; then
    echo "Error: Python3 not detected. Please install Python 3.7+ first."
    exit 1
fi

echo "Python environment detected."

echo "Starting frontend application..."
echo "Command: python3 main.py"
echo ""

python3 main.py

if [ $? -ne 0 ]; then
    echo ""
    echo "Error: Application exited with error code: $?"
    echo "Please check error messages and try again."
    exit 1
fi

echo ""
echo "Application exited successfully."
