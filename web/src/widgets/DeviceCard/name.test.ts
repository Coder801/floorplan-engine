import { beforeAll, describe, expect, it } from "vitest";
import i18n from "@/shared/i18n";
import { deviceName } from "./name";

beforeAll(async () => { await i18n.changeLanguage("ru"); });

describe("полное название аппарата", () => {
  it("name из сборки — как есть", () => {
    expect(deviceName({ kind: "diff", name: "Дифференциальный автомат 1P+N" })).toBe("Дифференциальный автомат 1P+N");
  });

  it("без name (старый .epd) — запасное по виду, на языке интерфейса", async () => {
    expect(deviceName({ kind: "rcd" })).toBe("УЗО (устройство защитного отключения)");
    expect(deviceName({ kind: "led_psu_din", name: " " })).toBe("Блок питания светодиодной ленты на DIN-рейку");
    await i18n.changeLanguage("en");
    expect(deviceName({ kind: "rcd" })).toBe("RCD (residual current device)");
    await i18n.changeLanguage("ru");
  });

  it("неизвестный вид без name — без названия", () => {
    expect(deviceName({ kind: "flux_capacitor" })).toBeNull();
  });
});
