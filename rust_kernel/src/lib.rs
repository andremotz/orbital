//! Rust kernel for the RK4 integration of the orbital simulation.
//!
//! The semantics are deliberately identical to `physics/integrator.py`: all
//! bodies are pulled through the four RK4 stages together, accelerations are
//! real SI values in m/s^2, and manoeuvre thrust enters as a constant
//! additional acceleration over the whole step. If either of the two
//! implementations diverges, `tests/test_rust_parity.py` fails.

use numpy::{PyArray1, PyArray2, PyArrayMethods, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// Components per state vector. Must match `DIMENSIONS` in
/// `data/constants.py`.
const DIMENSIONS: usize = 3;

/// Oblateness of a body: coefficient J2, equatorial radius and pole direction.
///
/// The pole direction is a unit vector in the simulation's frame of
/// reference. A `j2` of zero switches the contribution off.
pub struct Oblateness {
    pub j2: f64,
    pub equatorial_radius: f64,
    pub pole: [f64; DIMENSIONS],
}

/// Gravitational acceleration of all bodies in m/s^2.
///
/// `positions` and the result are laid out flat as
/// [x0, y0, z0, x1, y1, z1, ...]. `mus` are the standard gravitational
/// parameters GM, not masses. The thrust is added in directly, so the
/// stages carry it along.
fn accelerations(
    positions: &[f64],
    mus: &[f64],
    thrust: &[f64],
    oblateness: &[Oblateness],
    out: &mut [f64],
) {
    let n = mus.len();
    out.copy_from_slice(thrust);

    let mut delta = [0.0; DIMENSIONS];

    for i in 0..n {
        // Evaluate only the upper triangular matrix and exploit Newton's
        // third law -- halves the number of square-root computations.
        for j in (i + 1)..n {
            let mut distance_squared = 0.0;
            for axis in 0..DIMENSIONS {
                let component = positions[j * DIMENSIONS + axis] - positions[i * DIMENSIONS + axis];
                delta[axis] = component;
                distance_squared += component * component;
            }

            if distance_squared == 0.0 {
                continue;
            }

            let inverse_cube = 1.0 / (distance_squared * distance_squared.sqrt());
            let pull_i = mus[j] * inverse_cube;
            let pull_j = mus[i] * inverse_cube;

            for axis in 0..DIMENSIONS {
                out[i * DIMENSIONS + axis] += pull_i * delta[axis];
                out[j * DIMENSIONS + axis] -= pull_j * delta[axis];
            }
        }
    }

    add_oblateness(positions, mus, oblateness, out);
}

/// Additional acceleration from the equatorial bulge of oblate bodies.
///
/// The bulge lies around the rotation axis, which in the simulation's frame
/// of reference generally does not coincide with the z-axis. The separation
/// vector is therefore decomposed into components along and across the
/// polar axis.
fn add_oblateness(positions: &[f64], mus: &[f64], oblateness: &[Oblateness], out: &mut [f64]) {
    let n = mus.len();

    for (source, shape) in oblateness.iter().enumerate() {
        if shape.j2 == 0.0 {
            continue;
        }

        let scale =
            -1.5 * shape.j2 * mus[source] * shape.equatorial_radius * shape.equatorial_radius;

        for target in 0..n {
            if target == source {
                continue;
            }

            let mut offset = [0.0; DIMENSIONS];
            let mut distance_squared = 0.0;
            let mut along_pole = 0.0;
            for axis in 0..DIMENSIONS {
                let component =
                    positions[target * DIMENSIONS + axis] - positions[source * DIMENSIONS + axis];
                offset[axis] = component;
                distance_squared += component * component;
                along_pole += component * shape.pole[axis];
            }

            if distance_squared == 0.0 {
                continue;
            }

            let distance = distance_squared.sqrt();
            let ratio_squared = (along_pole / distance) * (along_pole / distance);
            let factor = scale / (distance_squared * distance_squared * distance);

            let perpendicular_weight = 1.0 - 5.0 * ratio_squared;
            let pole_weight = 3.0 - 5.0 * ratio_squared;

            for axis in 0..DIMENSIONS {
                let perpendicular = offset[axis] - along_pole * shape.pole[axis];
                out[target * DIMENSIONS + axis] += factor
                    * (perpendicular_weight * perpendicular
                        + pole_weight * along_pole * shape.pole[axis]);
            }
        }
    }
}

/// Performs one RK4 step for the whole system.
///
/// `positions` and `velocities` are advanced in place.
pub fn rk4_step(
    positions: &mut [f64],
    velocities: &mut [f64],
    mus: &[f64],
    thrust: &[f64],
    oblateness: &[Oblateness],
    time_step: f64,
) {
    let len = positions.len();
    let half_step = time_step / 2.0;

    let mut scratch_positions = vec![0.0; len];
    let mut scratch_velocities = vec![0.0; len];

    // k*_location is the stage's velocity, k*_velocity its acceleration
    let mut k1_acceleration = vec![0.0; len];
    let mut k2_acceleration = vec![0.0; len];
    let mut k3_acceleration = vec![0.0; len];
    let mut k4_acceleration = vec![0.0; len];

    accelerations(positions, mus, thrust, oblateness, &mut k1_acceleration);
    let k1_velocity = velocities.to_vec();

    for i in 0..len {
        scratch_positions[i] = positions[i] + k1_velocity[i] * half_step;
        scratch_velocities[i] = velocities[i] + k1_acceleration[i] * half_step;
    }
    accelerations(
        &scratch_positions,
        mus,
        thrust,
        oblateness,
        &mut k2_acceleration,
    );
    let k2_velocity = scratch_velocities.clone();

    for i in 0..len {
        scratch_positions[i] = positions[i] + k2_velocity[i] * half_step;
        scratch_velocities[i] = velocities[i] + k2_acceleration[i] * half_step;
    }
    accelerations(
        &scratch_positions,
        mus,
        thrust,
        oblateness,
        &mut k3_acceleration,
    );
    let k3_velocity = scratch_velocities.clone();

    for i in 0..len {
        scratch_positions[i] = positions[i] + k3_velocity[i] * time_step;
        scratch_velocities[i] = velocities[i] + k3_acceleration[i] * time_step;
    }
    accelerations(
        &scratch_positions,
        mus,
        thrust,
        oblateness,
        &mut k4_acceleration,
    );
    let k4_velocity = scratch_velocities.clone();

    let weight = time_step / 6.0;
    for i in 0..len {
        positions[i] +=
            weight * (k1_velocity[i] + 2.0 * (k2_velocity[i] + k3_velocity[i]) + k4_velocity[i]);
        velocities[i] += weight
            * (k1_acceleration[i]
                + 2.0 * (k2_acceleration[i] + k3_acceleration[i])
                + k4_acceleration[i]);
    }
}

/// New positions and velocities, each (n, 3).
type StepResult = (Py<PyArray2<f64>>, Py<PyArray2<f64>>);

/// One RK4 step for the whole system.
///
/// Expects `mus` (n,) as standard gravitational parameters GM, `positions`
/// (n, 3), `velocities` (n, 3) and `thrust` (n, 3) in m/s^2. `j2` (n,),
/// `equatorial_radii` (n,) and `poles` (n, 3) describe the oblateness; a j2
/// of zero treats the body as a sphere. New positions and velocities come
/// back as fresh arrays.
// The argument list is the Python calling convention: one array per
// quantity, as NumPy hands them over. Bundling them would only move the
// count into a Python-side wrapper.
#[allow(clippy::too_many_arguments)]
#[pyfunction]
fn rk4_step_python(
    py: Python<'_>,
    mus: &Bound<'_, PyArray1<f64>>,
    positions: &Bound<'_, PyArray2<f64>>,
    velocities: &Bound<'_, PyArray2<f64>>,
    thrust: &Bound<'_, PyArray2<f64>>,
    j2: &Bound<'_, PyArray1<f64>>,
    equatorial_radii: &Bound<'_, PyArray1<f64>>,
    poles: &Bound<'_, PyArray2<f64>>,
    time_step: f64,
) -> PyResult<StepResult> {
    let n_objects = mus.len();

    for (name, array) in [
        ("positions", positions),
        ("velocities", velocities),
        ("thrust", thrust),
        ("poles", poles),
    ] {
        let shape = array.shape();
        if shape != [n_objects, DIMENSIONS] {
            return Err(PyValueError::new_err(format!(
                "{} must have shape ({}, {}), but is {:?}",
                name, n_objects, DIMENSIONS, shape
            )));
        }
    }

    for (name, array) in [("j2", j2), ("equatorial_radii", equatorial_radii)] {
        if array.len() != n_objects {
            return Err(PyValueError::new_err(format!(
                "{} must have {} entries, but has {}",
                name,
                n_objects,
                array.len()
            )));
        }
    }

    // to_vec() requires contiguous memory and otherwise reports a clean
    // error, instead of risking undefined behaviour like as_slice().
    let mus_vec = mus.to_vec()?;
    let mut positions_vec = positions.to_vec()?;
    let mut velocities_vec = velocities.to_vec()?;
    let thrust_vec = thrust.to_vec()?;
    let j2_vec = j2.to_vec()?;
    let radii_vec = equatorial_radii.to_vec()?;
    let poles_vec = poles.to_vec()?;

    let oblateness: Vec<Oblateness> = (0..n_objects)
        .map(|i| {
            let mut pole = [0.0; DIMENSIONS];
            pole.copy_from_slice(&poles_vec[i * DIMENSIONS..(i + 1) * DIMENSIONS]);
            Oblateness {
                j2: j2_vec[i],
                equatorial_radius: radii_vec[i],
                pole,
            }
        })
        .collect();

    // The GIL is released for the pure number crunching
    py.detach(|| {
        rk4_step(
            &mut positions_vec,
            &mut velocities_vec,
            &mus_vec,
            &thrust_vec,
            &oblateness,
            time_step,
        )
    });

    let new_positions = PyArray2::from_vec2(py, &to_rows(&positions_vec))?;
    let new_velocities = PyArray2::from_vec2(py, &to_rows(&velocities_vec))?;

    Ok((new_positions.into(), new_velocities.into()))
}

/// Reshapes a flat [x0, y0, z0, x1, ...] buffer into rows.
fn to_rows(flat: &[f64]) -> Vec<Vec<f64>> {
    flat.chunks(DIMENSIONS).map(|row| row.to_vec()).collect()
}

// The module is installed as `reflown._kernel` (see pyproject.toml); the
// function name must match the final path component.
#[pymodule]
fn _kernel(_py: Python, m: &Bound<PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(rk4_step_python, m)?)?;
    Ok(())
}
