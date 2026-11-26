
import { NextResponse } from "next/server";

import { logEvent } from "@/lib/observability";

import {
  deleteAnalysisRecord,
  getAnalysisRecordById,
} from "@/lib/db/analyses";

type RouteContext = {
  params: Promise<{
    id: string;
  }>;
};

// GET /api/analyses/:id
export async function GET(
  _request: Request,
  context: RouteContext
) {
  const { id } = await context.params;
  const requestId = crypto.randomUUID();
  const headers = { "X-Request-ID": requestId };

  try {
    const record = await getAnalysisRecordById(
      id
    );

    if (!record) {
      return NextResponse.json(
        { error: "Analysis not found.", requestId },
        { status: 404, headers }
      );
    }

    return NextResponse.json(
      { record },
      { status: 200, headers }
    );
  } catch (error) {
    logEvent("error", "analyses.read.failed", {
      requestId,
      category: "database_error",
      errorName: error instanceof Error ? error.name : null,
    });

    return NextResponse.json(
      { error: "Failed to load analysis.", requestId },
      { status: 500, headers }
    );
  }
}

// DELETE /api/analyses/:id
export async function DELETE(
  _request: Request,
  context: RouteContext
) {
  const { id } = await context.params;
  const requestId = crypto.randomUUID();
  const headers = { "X-Request-ID": requestId };

  try {
    const deleted = await deleteAnalysisRecord(
      id
    );

    if (!deleted) {
      return NextResponse.json(
        { error: "Analysis not found.", requestId },
        { status: 404, headers }
      );
    }

    return new Response(null, {
      status: 204,
      headers,
    });
  } catch (error) {
    logEvent("error", "analyses.delete.failed", {
      requestId,
      category: "database_error",
      errorName: error instanceof Error ? error.name : null,
    });

    return NextResponse.json(
      { error: "Failed to delete analysis.", requestId },
      { status: 500, headers }
    );
  }
}

