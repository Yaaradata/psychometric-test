"use client";
import "../report.css";
import { ReportFlow } from "@/components/report/ReportFlow";
import { httpReportApi } from "@/lib/report-api";
import { createMockReportApi } from "@/mocks/report";

/** NEXT_PUBLIC_MOCK_API=1 uses the in-memory fake until the report endpoints are merged. */
const api = process.env.NEXT_PUBLIC_MOCK_API === "1" ? createMockReportApi() : httpReportApi;

export default function ReportPage() {
  return <ReportFlow api={api} />;
}
