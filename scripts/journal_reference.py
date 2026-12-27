"""Independent total-angular-momentum-zero reference, separate from the Gaussian trial solver."""
from math import sqrt

import numpy as np
from scipy.interpolate import BSpline
import scipy.linalg as la
import scipy.sparse as sp
from scipy.sparse.linalg import eigsh

from journal_values import require


def radial(mesh, charge=2, scale=1):
    """Dirichlet reduced radial modes for kinetic -d²/dr², with centrifugal barriers."""
    channels,cells,nx,_,box = mesh
    degree = 6
    grid = np.linspace(0.,1.,cells+1)**1.25*box
    x,w = np.polynomial.legendre.leggauss(11)
    r = (grid[:-1,None]+.5*(x+1)*np.diff(grid)[:,None]).ravel()
    w = (.5*w*np.diff(grid)[:,None]).ravel()
    knots = np.r_[[0.]*degree,grid,[box]*degree]
    functions = BSpline(knots,np.eye(knots.size-1-degree)[:,1:-1],degree)
    f,g = functions(r), functions(r,1)
    def matrix(v):
        return f.T @ (f*(w*v)[:,None])
    overlap = matrix(1.)
    base = g.T @ (g*w[:,None]) + matrix(scale*r*r+charge/r)
    centrifugal = matrix(1/(r*r))
    sectors = []
    for ell in range(channels):
        values,coeff = la.eigh(base+ell*(ell+1)*centrifugal,overlap,subset_by_index=(0,nx-1),driver="gvx")
        phi = f @ coeff
        require(np.max(abs(phi.T @ (phi*w[:,None])-np.eye(nx))) < 1e-9,"Radial normalization failed")
        sectors.append((values,phi))
    return sectors,w,r


def spectrum(b,m,radials,ny,delta):
    """Legendre coupling changes angular order by one. y uses normalized oscillator functions."""
    sectors,w,r = radials
    nx,channels = len(sectors[0][0]),len(sectors)
    u = 2*m/(m+2)
    omega = sqrt(4*b/u)
    beta = u*omega
    n = np.arange(ny,dtype=float)
    diagonal,x2,y2,off_diagonal = [],[],[],[]
    for ell,(energies,f) in enumerate(sectors):
        diagonal.append((energies[:,None]+omega*(2*n+ell+1.5)).ravel())
        off = -np.sqrt(n[1:]*(n[:-1]+ell+1.5))
        y2.append((np.diag(2*n+ell+1.5)+np.diag(off,1)+np.diag(off,-1))/beta)
        x2.append(f.T @ (f*(w*r*r)[:,None]))
        if ell+1 < channels:
            angular = (ell+1)/sqrt((2*ell+1)*(2*ell+3))
            x = f.T @ (sectors[ell+1][1]*(w*r)[:,None])
            y = (np.diag(np.sqrt(n+ell+1.5))-np.diag(np.sqrt(n[1:]),-1))/sqrt(beta)
            off_diagonal.append(sp.kron(sp.csr_matrix(x*angular),sp.csr_matrix(y),format="csr"))
    cross = sp.bmat([[off_diagonal[i] if j==i+1 else off_diagonal[j].T if i==j+1 else None
                       for j in range(channels)] for i in range(channels)],format="csr")
    h = sp.diags(np.concatenate(diagonal),format="csr")+2*b*delta*cross
    start = np.zeros(h.shape[0])
    start[0] = 1
    values,vectors = eigsh(h,k=1,tol=5e-13,which="SA",maxiter=10000,v0=start)
    e,v = values[0],vectors[:,0]
    require(la.norm(h@v-e*v) < 1e-8,"Reference solver did not converge")
    z = v@(cross@v)
    state = v.reshape(channels,nx,ny)
    xx = sum(np.sum(f*(a@f)) for f,a in zip(state,x2,strict=True))
    yy = sum(np.sum(f*(f@a)) for f,a in zip(state,y2,strict=True))
    return np.array([e,sqrt(xx),sqrt(yy+xx/4+z),sqrt(yy+xx/4-z)])


def harmonic(a,b,m,delta):
    """Normal modes with and without explicit translation removal."""
    weights = 2*a*a*np.diag([1-b/2,(1+delta)*b,(1-delta)*b])
    def solve(pairs):
        d,q = la.eigh(pairs.T@weights@pairs)
        require(len(d)==2 or abs(d[0])<1e-10, "Unexpected translation mode")
        freq = np.sqrt(d[-2:])
        return np.r_[1.5*sum(freq),np.sqrt(1.5*((pairs@q[:,-2:])**2/freq).sum(axis=1))]
    x = solve(np.array([[1.,0],[.5,1],[-.5,1]])@np.diag([sqrt(2),sqrt(1/m+.5)]))
    y = solve(np.array([[1.,-1,0],[1,0,-1],[0,1,-1]])@np.diag([1,1,1/sqrt(m)]))
    require(np.max(abs(x-y)) < 1e-10, "Normal modes disagree")
    return x


def derivatives(b,m,delta,mesh,h):
    """Four-point energy derivatives with respect to each pair's spring coefficient."""
    def energy(k):
        k1,k2,k3 = k
        basis = radial(mesh,scale=k1+(k2+k3)/4)
        return spectrum((k2+k3)/2,m,basis,mesh[3],(k2-k3)/(k2+k3))[0]
    springs = np.array([1-b/2,b*(1+delta),b*(1-delta)])
    response = []
    for move in h*np.eye(3):
        l2,l1,r1,r2 = [energy(springs+t*move) for t in (-2,-1,1,2)]
        response.append(sqrt((l2-8*l1+8*r1-r2)/(12*h)))
    return np.asarray(response)


def references(systems,extra):
    from journal_modes import exact
    meshes = extra["meshes"]
    bases = [radial(mesh) for mesh in meshes]
    control = radial(meshes[1],charge=0)
    def rounded(values):
        return [round(float(t),9) for t in values]
    rows = []
    for b,m in systems:
        e,distances = exact(1,b,m)
        uncoupled = spectrum(b,m,bases[1],meshes[1][3],0)
        require(np.max(abs(uncoupled/[e,*distances]-1)) < 1e-8, "Separable control failed")
        for delta in extra["asymmetry"]:
            quadratic = spectrum(b,m,control,meshes[1][3],delta)
            require(np.max(abs(quadratic/harmonic(1,b,m,delta)-1)) < 1e-8, "Harmonic control failed")
            grid = [spectrum(b,m,basis,mesh[3],delta) for basis,mesh in zip(bases,meshes,strict=True)]
            gradient = derivatives(b,m,delta,extra["derivative_mesh"],extra["step"])
            require(max(np.max(abs(grid[-1]/grid[-2]-1)),np.max(abs(gradient/grid[-1][1:]-1)))
                    < extra["precision"], "Refine the independent reference before classifying errors")
            rows.append(dict(coupling=b,mass=m,delta=delta,grids=list(map(rounded,grid)),
                             derivative=rounded(gradient),harmonic=rounded(quadratic),separable=rounded(uncoupled)))
    return rows
