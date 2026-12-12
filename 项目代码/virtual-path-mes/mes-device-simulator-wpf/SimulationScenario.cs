namespace MESDeviceSimulator;

/// <summary>
/// 模拟场景预设：一键切换设备运行态势
/// </summary>
public class SimulationScenario
{
    public string Name { get; set; } = "";
    public double BaseTemp { get; set; }        // 温度基准（回流焊炉体 230-250℃ / 波峰焊锡炉 255-265℃）
    public double TempJitter { get; set; }      // 温度波动幅度
    public double BaseSpeed { get; set; }       // 链速基准 m/min
    public double SpeedJitter { get; set; }     // 链速波动幅度
    public double AlarmRate { get; set; }       // 故障概率 (0~1)
    public string DefaultStatus { get; set; } = "ONLINE";
    public bool HighTemp { get; set; }          // 是否高温场景（发送时叠加）

    public static List<SimulationScenario> Presets => new()
    {
        new SimulationScenario { Name = "正常运行", BaseTemp = 240, TempJitter = 4, BaseSpeed = 1.5, SpeedJitter = 0.2, AlarmRate = 0.02, DefaultStatus = "ONLINE" },
        new SimulationScenario { Name = "满载生产", BaseTemp = 248, TempJitter = 5, BaseSpeed = 1.8, SpeedJitter = 0.15, AlarmRate = 0.03, DefaultStatus = "ONLINE" },
        new SimulationScenario { Name = "高温告警", BaseTemp = 268, TempJitter = 6, BaseSpeed = 1.2, SpeedJitter = 0.3, AlarmRate = 0.35, DefaultStatus = "ALARM" },
        new SimulationScenario { Name = "突发故障", BaseTemp = 225, TempJitter = 10, BaseSpeed = 0.3, SpeedJitter = 0.2, AlarmRate = 0.8, DefaultStatus = "OFFLINE" },
        new SimulationScenario { Name = "维护停机", BaseTemp = 30, TempJitter = 2, BaseSpeed = 0, SpeedJitter = 0, AlarmRate = 0.0, DefaultStatus = "MAINTENANCE" },
    };

    /// <summary>
    /// 按设备类型返回典型运行参数基准（温度 ℃ / 链速 m/min），用于批量模拟初始化：
    /// 回流焊炉炉体 230-250℃、波峰焊机锡炉 255-265℃，印刷机/贴片机/AOI/ICT 为常温设备
    /// </summary>
    public static (double BaseTemp, double TempJitter, double BaseSpeed, double SpeedJitter) ProfileFor(string deviceType) => deviceType switch
    {
        "锡膏印刷机" => (25, 2, 0.8, 0.2),
        "贴片机" => (28, 3, 1.0, 0.2),
        "回流焊炉" => (240, 5, 1.5, 0.3),
        "波峰焊机" => (260, 5, 1.2, 0.3),
        "AOI检测仪" => (26, 2, 0.8, 0.2),
        "ICT测试仪" => (26, 2, 0.6, 0.15),
        _ => (25, 3, 1.0, 0.2),
    };
}
