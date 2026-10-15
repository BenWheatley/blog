#!/usr/bin/python3

import numpy as np
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker

# based on code in https://splittinginfinity.substack.com/p/tech-im-skeptical-of-and-why by Sam Harsimony, zoomed in and (IMO) cleaned up

# ── Constants & parameters ──────────────────────────────────────────────────
SIGMA = 5.670374419e-8   # Stefan-Boltzmann constant  [W m⁻² K⁻⁴]
EPSILON = 0.9            # Emissivity of anodized aluminum
A = 1.0                  # Radiator area              [m²]
H = 10.0                 # Convective heat-transfer coefficient [W m⁻² K⁻¹]

T_ENV_EARTH = 293.0      # Earth ambient temperature  [K]
T_ENV_SPACE = 2.7        # CMB / deep-space temperature [K]

# ── Temperature range (Kelvin for physics, Celsius for display) ─────────────
T_K = np.linspace(293, 380, 380)
T_C = T_K - 273.15       # Convert to Celsius for x-axis

# ── Heat transfer calculations ───────────────────────────────────────────────
q_rad_earth = EPSILON * SIGMA * (T_K**4 - T_ENV_EARTH**4)
q_rad_space = EPSILON * SIGMA * (T_K**4 - T_ENV_SPACE**4)
q_conv_earth = H * A * (T_K - T_ENV_EARTH)

q_total_earth = q_rad_earth + q_conv_earth
q_total_space = q_rad_space

# ── Plot ─────────────────────────────────────────────────────────────────────
fig, ax = plt.subplots(figsize=(9, 6))
fig.patch.set_facecolor("#ffffff")
ax.set_facecolor("#ffffff")

ax.plot(T_C, q_total_space / 1000, color="#1a6faf", linewidth=2.4, linestyle='-',
        label="Space, radiative only")
ax.plot(T_C, q_total_earth / 1000, color="#2ca02c", linewidth=2.4, linestyle='--',
        label="Earth, sum of convective and net radiative")

ax.axhline(0, color="gray", linewidth=0.8)

ax.set_xlabel("Radiator Temperature  [°C]", fontsize=13)
ax.set_ylabel("Heat Rejected  [kW]", fontsize=13)
ax.set_title("Heat Rejected vs Radiator Temperature:\nEarth vs Space",
             fontsize=14, fontweight="bold", pad=14)

ax.xaxis.set_minor_locator(ticker.AutoMinorLocator())
ax.yaxis.set_minor_locator(ticker.AutoMinorLocator())
ax.grid(which="major", linewidth=0.6, alpha=0.7)
ax.grid(which="minor", linewidth=0.4, alpha=0.4)

plt.axvline(
    x=75,
    color='black',
    linestyle=':',
    linewidth=2.4,
    label='Normal chip operating temperature (~75°C)'
)

ax.legend(fontsize=11, framealpha=0.9)

assumptions = (
    "Assumptions\n"
    r"$\varepsilon$ = 0.9   (anodized aluminium)"
    "\n"
    r"$A$ = 1 m²"
    "\n"
    r"$h$ = 10 W m⁻² K⁻¹"
    "\n"
    r"$T_{env,Earth}$ = 20 °C  (293 K)"
    "\n"
    r"$T_{env,Space}$ = −270.45 °C  (2.7 K)"
)
ax.text(0.95, 0.05, assumptions, transform=ax.transAxes,
        fontsize=9, verticalalignment="bottom", horizontalalignment='right',
        bbox=dict(boxstyle="round,pad=0.5", facecolor="white",
                  edgecolor="gray", alpha=0.85))

plt.tight_layout()
plt.show()