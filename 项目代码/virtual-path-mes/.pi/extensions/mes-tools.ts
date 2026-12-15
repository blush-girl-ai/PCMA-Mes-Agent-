// MES 只读工具扩展：查询工单状态
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

export default function (pi: ExtensionAPI) {
  pi.registerTool({
    name: "query_work_order_status",
    description: "查询 MES 工单状态（只读）。返回工单状态、工序与证据字段。",
    parameters: {
      type: "object",
      properties: {
        orderId: { type: "string", description: "工单号，必须类似 WO-001" }
      },
      required: ["orderId"]
    },
    execute: async (args: any) => {
      const rawOrderId = args?.orderId ?? args?.order_id ?? "";
      const orderId = String(rawOrderId).trim().toUpperCase();
      console.log("[mes-tools] received args:", JSON.stringify(args), "normalized:", orderId);

      const mockDb: Record<string, any> = {
        "WO-001": { orderId: "WO-001", status: "in_progress", step: "SMT贴片", line: "PCBA-01" },
        "WO-002": { orderId: "WO-002", status: "queued", step: "待排产", line: "PCBA-02" }
      };
      const hit = mockDb[orderId];
      const data = hit ?? { orderId, status: "not_found" };

      return {
        content: [{
          type: "text",
          text: JSON.stringify({
            ...data,
            evidence: {
              source: "mock_mes",
              timestamp: new Date().toISOString(),
              read_only: true,
              matched: !!hit,
              receivedOrderId: orderId
            }
          }, null, 2)
        }]
      };
    }
  });
}
}