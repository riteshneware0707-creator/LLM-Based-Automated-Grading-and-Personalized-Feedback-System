import main


def test_calibration_dataset_is_not_exposed_as_an_api_route():
    assert all(
        route.path != "/api/calibration-dataset" for route in main.app.routes
    )
