# Databricks notebook source
# Install the wheel first (see README), then run.
from delta_vitals import HealthChecker

checker = HealthChecker(spark=spark, snapshot_path="/tmp/delta-vitals-snapshots.json")  # noqa: F821
report = checker.scan("main.sales")
report.show()
displayHTML(report.to_html())  # noqa: F821
