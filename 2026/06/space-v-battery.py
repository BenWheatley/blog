#!python3

from matplotlib import pyplot as plt
import numpy as np

# Given axes
x = np.array([10, 20, 40, 80, 160, 320, 640, 1280, 2560], dtype=float)  # $/kg to LEO
y = np.array([10, 20, 40, 80, 160, 320], dtype=float)  # $/kWh battery capacity

# Assumption (not provided): PV mass per kW (kg/kW)
m_pv = 5.0  # adjustable placeholder

hours_5y = 24 * 365.25 * 5
battery_amort_factor = 24 / (5 * 365.25)  # ~0.0131

# Grid
X, Y = np.meshgrid(x, y)

# Costs
cost_kW_LEO = X * m_pv
cost_kWh_LEO = cost_kW_LEO * hours_5y

battery_amort = Y * battery_amort_factor

# Ratio: >1 means space PV energy is more expensive than battery
R = cost_kWh_LEO / battery_amort

plt.figure()
cs = plt.contourf(X, Y, R, levels=20)
plt.colorbar(cs, label="Cost ratio (space PV energy / battery amortized)")
plt.contour(X, Y, R, levels=[1], colors='black')

plt.xlabel("Cost per kg to LEO ($/kg)")
plt.ylabel("Battery $/kWh capacity ($/kWh)")
plt.title("Space PV vs Battery Break-even Map (assumes 5 kg/kW PV mass)")

plt.tight_layout()
plt.show()