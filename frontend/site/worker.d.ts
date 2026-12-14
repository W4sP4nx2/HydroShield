declare const worker: {
  fetch(request: Request, env: Record<string, never>): Response | Promise<Response>;
};
export function reviewOptions(caseId: string): Record<string, {title: string, why: string}>;
export default worker;
