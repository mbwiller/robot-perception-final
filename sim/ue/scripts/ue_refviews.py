"""Fixed reference views of the campus and the bridge, chosen to match published photographs so renders can be
compared with them side by side. Import inside the editor:

    import importlib, ue_refviews; importlib.reload(ue_refviews)
    ue_refviews.render()                       # all views -> sim/ue/renders/refviews/
    ue_refviews.render(["bloomberg_lawn"])     # a subset

Each entry: camera position (model metres), look-at point, horizontal field of view (degrees), image size."""
import importlib

import ue_shots

VIEWS = {
    # campus aerials
    "aerial_south": ((-420.0, -40.0, 170.0), (70.0, 0.0, 25.0), 50.0, (1600, 1067)),
    "aerial_plaza": ((-175.0, 0.0, 105.0), (5.0, -12.0, 8.0), 62.0, (1600, 1100)),
    "aerial_southeast": ((-260.0, -330.0, 120.0), (45.0, -15.0, 30.0), 50.0, (1600, 900)),
    # bridge
    "bridge_from_manhattan": ((235.0, 300.0, 2.0), (150.0, 40.0, 45.0), 75.0, (1600, 1250)),
    "bridge_from_queens": ((330.0, -720.0, 230.0), (160.0, 80.0, 40.0), 45.0, (1600, 900)),
    "bridge_elevation": ((-650.0, -250.0, 120.0), (175.0, 0.0, 55.0), 50.0, (1600, 900)),
    # buildings
    "bloomberg_lawn": ((-66.0, -50.0, 1.7), (-27.0, 4.0, 12.0), 72.0, (1600, 870)),
    "tata_plaza": ((-44.0, -12.0, 1.7), (-34.0, -52.0, 15.0), 80.0, (1600, 900)),
    "tata_lawn": ((-104.0, -70.0, 1.7), (-52.0, -62.0, 17.0), 62.0, (1200, 1200)),
    "house_southwest": ((27.0, -60.0, 1.7), (58.0, -68.0, 44.0), 80.0, (1000, 1540)),
    "house_from_queens": ((-70.0, -370.0, 3.0), (58.0, -70.0, 40.0), 26.0, (1000, 1260)),
    "verizon_above": ((-4.0, -9.0, 30.0), (33.0, -22.0, 8.0), 62.0, (1600, 1080)),
    "verizon_walk": ((2.0, -5.0, 1.7), (30.0, -14.0, 9.0), 92.0, (1600, 1067)),
    "hotel_from_manhattan": ((25.0, 290.0, 3.0), (66.0, 0.0, 36.0), 24.0, (1000, 1250)),
    "hotel_base": ((57.0, 42.0, 1.7), (79.0, 17.0, 8.0), 70.0, (1200, 800)),
    # grounds
    "lawn_north": ((-195.0, -42.0, 26.0), (0.0, -18.0, 22.0), 68.0, (1600, 900)),
    "plaza_eye": ((-104.0, -24.0, 1.7), (-40.0, -20.0, 7.0), 75.0, (1600, 900)),
    "techwalk_eye": ((-58.0, -26.0, 1.7), (30.0, -22.0, 9.0), 75.0, (1600, 900)),
    # rest of the island
    "island_south": ((-1080.0, 0.0, 230.0), (-150.0, 0.0, 10.0), 42.0, (1100, 1500)),
    "island_north": ((2700.0, -10.0, 260.0), (1500.0, 0.0, 0.0), 55.0, (1600, 900)),
    "southtown": ((120.0, -330.0, 230.0), (520.0, -30.0, 20.0), 55.0, (1600, 1000)),
    "midisland": ((640.0, 330.0, 280.0), (1050.0, -20.0, 10.0), 55.0, (1600, 1000)),
    "northtown": ((1050.0, -380.0, 300.0), (1500.0, -20.0, 10.0), 55.0, (1600, 1000)),
    "octagon_coler": ((1500.0, 300.0, 300.0), (2000.0, -20.0, 0.0), 55.0, (1600, 1000)),
    "southpoint": ((-250.0, -200.0, 170.0), (-560.0, 0.0, 0.0), 55.0, (1600, 1000)),
    # what the drone sees
    "drone_30m_techwalk": ((-115.0, -28.0, 30.0), (0.0, -20.0, 0.0), 80.0, (1600, 900)),
    "drone_nadir_60m": ((0.0, -20.0, 60.0), (0.5, -20.0, 0.0), 90.0, (1400, 1400)),
}


def render(names=None, folder="refviews", ev100=None):
    importlib.reload(ue_shots)
    for name in names or VIEWS:
        cam, look, fov, size = VIEWS[name]
        ue_shots.shot(name, cam, look, fov, size, folder=folder, ev100=ev100)
