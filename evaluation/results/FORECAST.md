# Hourly next-reading forecast — per-cell error on real KPIs

Generated 2026-12-28T15:43:47.718667+00:00 by `evaluation/forecast_eval.py` (2000 cells).

Scope: the project forecasts the **next hourly reading** (h = 1), the only horizon the API serves. h = 2 and 3 show how the error grows. The data is hourly, so no shorter horizon is offered or claimed.

| KPI | h | persistence MAE / RMSE | mean6 MAE / RMSE | linear6 MAE / RMSE | best (MAE) |
|---|---|---|---|---|---|
| cell_availability | 1 | 0.473 / 5.968 | 0.954 / 6.085 | 1.298 / 9.037 | persistence |
| cell_availability | 2 | 0.555 / 6.527 | 1.015 / 6.376 | 1.757 / 11.504 | persistence |
| cell_availability | 3 | 0.587 / 6.760 | 1.016 / 6.445 | 2.139 / 13.781 | persistence |
| csfb_sr | 1 | 0.140 / 1.028 | 0.140 / 1.009 | 0.187 / 1.173 | mean6 |
| csfb_sr | 2 | 0.148 / 1.172 | 0.145 / 1.054 | 0.222 / 1.512 | mean6 |
| csfb_sr | 3 | 0.152 / 1.258 | 0.149 / 1.082 | 0.258 / 1.823 | mean6 |
| dl_throughput_mbps | 1 | 3.242 / 5.256 | 3.022 / 4.639 | 3.801 / 5.943 | mean6 |
| dl_throughput_mbps | 2 | 3.663 / 5.807 | 3.159 / 4.821 | 4.757 / 7.357 | mean6 |
| dl_throughput_mbps | 3 | 3.784 / 5.938 | 3.262 / 4.964 | 5.543 / 8.447 | mean6 |
| handover_success_rate | 1 | 0.709 / 3.851 | 0.786 / 3.972 | 0.922 / 4.478 | persistence |
| handover_success_rate | 2 | 0.816 / 4.508 | 0.829 / 4.256 | 1.173 / 5.790 | persistence |
| handover_success_rate | 3 | 0.878 / 4.861 | 0.869 / 4.499 | 1.400 / 6.924 | mean6 |
| kpi_dcr | 1 | 0.023 / 0.184 | 0.022 / 0.155 | 0.028 / 0.204 | mean6 |
| kpi_dcr | 2 | 0.024 / 0.181 | 0.022 / 0.146 | 0.033 / 0.236 | mean6 |
| kpi_dcr | 3 | 0.025 / 0.179 | 0.023 / 0.152 | 0.038 / 0.273 | mean6 |
| kpi_erab_sr | 1 | 0.149 / 0.967 | 0.137 / 0.734 | 0.173 / 0.890 | mean6 |
| kpi_erab_sr | 2 | 0.156 / 0.877 | 0.140 / 0.726 | 0.207 / 0.912 | mean6 |
| kpi_erab_sr | 3 | 0.162 / 0.951 | 0.144 / 0.743 | 0.240 / 1.040 | mean6 |
| kpi_hosr_inter_freq | 1 | 0.438 / 2.223 | 0.438 / 1.987 | 0.564 / 2.377 | persistence |
| kpi_hosr_inter_freq | 2 | 0.473 / 2.420 | 0.451 / 2.068 | 0.686 / 2.885 | mean6 |
| kpi_hosr_inter_freq | 3 | 0.487 / 2.480 | 0.462 / 2.115 | 0.797 / 3.326 | mean6 |
| kpi_hosr_inter_rat | 1 | 0.480 / 4.532 | 0.629 / 4.771 | 0.627 / 5.007 | persistence |
| kpi_hosr_inter_rat | 2 | 0.626 / 5.441 | 0.710 / 5.295 | 0.858 / 6.499 | persistence |
| kpi_hosr_inter_rat | 3 | 0.705 / 5.887 | 0.771 / 5.642 | 1.073 / 7.807 | persistence |
| kpi_rrc_sr | 1 | 0.141 / 0.825 | 0.151 / 0.977 | 0.182 / 0.977 | persistence |
| kpi_rrc_sr | 2 | 0.160 / 1.029 | 0.161 / 1.102 | 0.231 / 1.299 | persistence |
| kpi_rrc_sr | 3 | 0.168 / 1.135 | 0.168 / 1.205 | 0.274 / 1.577 | mean6 |
| ul_throughput_mbps | 1 | 0.970 / 1.792 | 0.879 / 1.537 | 1.118 / 1.892 | mean6 |
| ul_throughput_mbps | 2 | 1.068 / 1.929 | 0.912 / 1.576 | 1.369 / 2.271 | mean6 |
| ul_throughput_mbps | 3 | 1.096 / 1.958 | 0.932 / 1.602 | 1.582 / 2.598 | mean6 |

Best method count: mean6=19, persistence=11
