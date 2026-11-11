const PIPELINE_ACTIONS = new Set([
  "/silence", "/audio/denoise", "/audio/normalize", "/editing/voice",
  "/editing/grade", "/editing/motion", "/video/reframe", "/editing/reel",
  "/captions", "/editing/word-captions", "/editing/speech-zoom", "/transcript",
]);

export function buildPipelineRequest(requests) {
  if (!Array.isArray(requests) || !requests.length) throw new Error("No editing steps were provided.");
  const filepath = requests[0]?.payload?.filepath;
  if (!filepath) throw new Error("Choose a source video first.");
  const steps = requests.map(request => {
    if (!PIPELINE_ACTIONS.has(request.endpoint)) throw new Error("This plan includes an action that cannot be chained. Use its standalone tool.");
    if (request.payload?.filepath !== filepath) throw new Error("All steps must use the same selected source.");
    const params = {...request.payload};
    delete params.filepath;
    return {action: request.endpoint, params};
  });
  return {endpoint: "/editing/pipeline", payload: {filepath, steps}};
}

/** A multi-step plan runs once in the backend; only its completed timeline is imported. */
export async function executeChatPlan(requests, { runJob, importTimeline, usePipeline = false }) {
  const batch = usePipeline || requests.length > 1;
  const execution = batch ? [buildPipelineRequest(requests)] : requests;
  const outcomes = [];
  for (const request of execution) {
    const result = await runJob(request);
    if (!result || typeof result !== "object") throw new Error("The backend returned no result.");
    if (result.error) throw new Error(result.error);
    if (batch && (result.status !== "complete" || result.decode_ok !== true || !result.xml_path)) {
      throw new Error("The editing pipeline did not finish verification. Nothing was imported.");
    }
    let host = null;
    if (result.xml_path) {
      host = await importTimeline(result.xml_path, request);
      if (!host?.ok) throw new Error(host?.reason || "Timeline import failed.");
    }
    outcomes.push({request, result, host});
  }
  return {
    outcomes,
    xmlArtifacts: outcomes.filter(item => item.result.xml_path).length,
    verifiedImports: outcomes.filter(item => item.host?.verification_status === "verified").length,
  };
}
