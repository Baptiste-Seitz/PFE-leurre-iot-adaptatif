"""Optional CPU forecast. No model is fetched at runtime."""

from lab.plant import Sample


def load_forecaster(model_dir):
    import torch
    from chronos import Chronos2Pipeline

    torch.set_num_threads(min(4, torch.get_num_threads()))
    model = Chronos2Pipeline.from_pretrained(str(model_dir), device_map="cpu",
                                            local_files_only=True, torch_dtype=torch.float32)

    def forecast(past, horizon):
        history = torch.tensor([[s.temperature for s in past], [s.pressure for s in past]])
        quantiles, _ = model.predict_quantiles([history], prediction_length=horizon,
                                                quantile_levels=[0.5])
        medians = quantiles[0][:, :, 0]
        return [Sample(float(t), float(p)) for t, p in zip(*medians)]

    return forecast


def anchored(last, trajectory):
    """Join the median path at the handoff; bound slopes to the running regime."""
    if not trajectory:
        return []
    first = trajectory[0]
    dt, dp = last.temperature - first.temperature, last.pressure - first.pressure
    current = last
    result = []
    for point in trajectory:
        temp_goal, pressure_goal = point.temperature + dt, point.pressure + dp
        if not (0 <= temp_goal <= 120 and 0 <= pressure_goal <= 12):
            raise ValueError("Forecast outside process envelope")
        current = Sample(current.temperature + max(-.35, min(.35, temp_goal - current.temperature)),
                         current.pressure + max(-.12, min(.12, pressure_goal - current.pressure)),
                         last.valve_open, last.status)
        result.append(current)
    return result
