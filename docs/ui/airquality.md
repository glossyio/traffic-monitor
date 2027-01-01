---
description: "The air quality dashboard: display Air Quality Index (AQI), temperature, humidity, barometric pressure, dew point, light level, particulate measurements, and gas measurements. For each of these, the dashboard shows current values and the last 24 hours of measurements taken every 5 minutes."
---

The air quality dashboard shows data from an installed and configured [air quality sensor](../add-ons/air-quality.md). If a traffic monitor has multiple sensors, select one from the pull down near the top-left to display the measurements from that sensor.

Open `http://<device>/dashboard/air-quality`, or open **Dashboard** from the home page, which opens on the monitoring dashboard. Then click on the "hamburger" ![hamburger icon](../assets/images/hamburger-icon.png) icon in the top-left corner and select "Air Quality".

<figure markdown="span">
<img src="../assets/images/AQ-dashboard-top-half.png" alt="The top half of the Air Quality dashboard, showing AQI and environmental measurements">
  <figcaption>The top half of the Air Quality dashboard, showing AQI and environmental measurements.</figcaption>
</figure>
<figure markdown="span">
<img src="../assets/images/AQ-dashboard-top-half.png" alt="The bottom half of the Air Quality dashboard, showing particulate matter and gas measurements">
  <figcaption>The bottom half of the Air Quality dashboard, showing particulate matter and gas measurements</figcaption>
</figure>

The air quality dashboard contains 4 sections, each showing a particular type of data. These are described below in clockwise order, starting with the top-left section.

All measurements on the Air Quality dashboard are updated every 5 minutes.

Technical details of the measurements shown on this dashboard are available from the [Pimaroni Enviro+](https://learn.pimoroni.com/article/getting-started-with-enviro-plus) website.

AQI and particulates measurements are only shown if the environmental monitor unit is equipped with a PMS5003 particulate concentration sensor.

# Air Quality Index (AQI)

This section contains several components:

1. **Select AQ Sensor**: lists every air quality sensor that is configured and enabled in [config.yml](../configuration/node-red-config.md#sensorsairquality_monitors), or "None". The dashboard shows measurements for the particular sensor selected in the pull-down.

2. **Current AQI**: The rectangle below the Select AQ Sensor area shows the current AQI, based on the latest 5-minute sample. The rectangle's color, the label ("Good", etc.), and the advice just below the AQI value are as recommended by the Environmental Protection Agency (EPA).

3. **AQI Gauge**: the "speed meter" symbol to the right of the Current AQI rectangle shows the current AQI in graphic form.

4. **AQI Chart**: the line chart below the Current AQI rectangle and gauge shows the AQIs measured every 5 minutes for the last 24 hours.

The AQI is calculated according to the [2024 EPA standard](https://www.ecfr.gov/current/title-40/chapter-I/subchapter-C/part-58/appendix-Appendix%20G%20to%20Part%2058) and in the EPA's [Technical Assistance document](https://document.airnow.gov/technical-assistance-document-for-the-reporting-of-daily-air-quailty.pdf). This is slightly different from the earlier version of the standard that is used by PurpleAir.

# Temperature, Humidity, Barometric Pressure, Dew Point, Light

The top-right section shows a number of environmental measurements, both as current values and as a chart showing the measurements taken every 5 minutes for the past 24 hours.

- temperature in degrees Fahrenheit
- relative humidity as a percentage, meaning how close the air is to holding the maximum water vapor at the current temperature
- barometric pressure in inches of Mercury (inHg)
- dew point in degrees Fahrenheit, the temperature to which air must cool to become 100% saturated and form dew or fog
- light level in lux, how much visible light lands on a surface

Temperature, humidity, barometric pressure, dew point, and light level are charted against the left-side Y axis. Barometric pressure uses a different scale, which is shown on the right-side Y axis.

# Particulates

Particulate matter is solid particles and liquid droplets found in the air. The bottom-left section of the Air Quality dashboard shows measurements of microscopic particles that are of general concern because small particles can be inhaled and cause disease. These measurements are in micrometers.

The Air Quality monitor measures these particles at three sizes:

- PM1 is particles smaller than 1 micrometer, about 1/70th of a human hair
- PM2.5 is particles smaller than 2.5 micometers
- PM10 is particles smaller than 10 micrometers

Note that PM10 measurements include all PM2.5- and PM1-size particles. Similarly, PM2.5 measurements include PM1-size particles. Therefore, PM10 always reads larger than PM2.1, which itself reads larger than PM1.

Particulates are shown only if a PMS5003 sensor is installed in the Enviro+ monitor. Technical details of this sensor can be found at various sites, such as [here](https://www.aqmd.gov/docs/default-source/aq-spec/resources-page/plantower-pms5003-manual_v2-3.pdf).

# Gases

The bottom-right section of the Air Quality dashboard shows the concentration in the air of three types of gases. These measurements are in parts per million (ppm), meaning the number of molecules of each gas per million molecules of air.

- Reducing gases, such as hydrogen (H<sub>2</sub>) and carbon monoxide (CO)
- Oxidizing gases, such as nitrogen dioxide (NO<sub>2</sub>)
- Ammonia

A [MiCS-6814](https://www.sgxsensortech.com/content/uploads/2015/02/1143_Datasheet-MiCS-6814-rev-8.pdf) sensor unit produces these measurements.
