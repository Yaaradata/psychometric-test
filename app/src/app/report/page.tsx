"use client";
import "../report.css";
import { ReportFlow } from "@/components/report/ReportFlow";
import { httpReportApi } from "@/lib/report-api";

export default function ReportPage() {
  return <ReportFlow api={httpReportApi} />;
}
